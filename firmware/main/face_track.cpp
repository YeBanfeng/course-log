/*
 * ESP32-S3 UVC camera + on-device face detection
 *
 *   UVC (MJPEG 640x480)  ->  JPEG decode (1/2 scale -> 320x240 RGB888)
 *                        ->  esp-dl HumanFaceDetectMSR01
 *                        ->  face box in normalized coordinates
 *                        ->  curtain target position (0..100 %)
 *
 * Output on UART0 (115200), one line per detection:
 *   FACE,<seq>,<score>,<cx>,<cy>,<w>,<h>,<target>
 *   NOFACE,<seq>,<target>
 *
 * cx/cy  : face box centre, normalized 0..1 (0 = left/top of image)
 * w/h    : box size, normalized
 * target : curtain position, 0 = left end, 100 = right end
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <cmath>
#include <list>
#include <vector>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_heap_caps.h"
#include "driver/ledc.h"
#include "driver/uart.h"

#include "usb/usb_host.h"
#include "usb/uvc_host.h"
#include "esp_jpeg_dec.h"

#include "human_face_detect_msr01.hpp"
#include "test_face.h"

static const char *TAG = "FACE";

#define USB_HOST_PRIORITY       15
#define STREAM_QUEUE_LEN        2
#define FRAME_BUFFERS           3

/* the decoded image fed to the detector */
#define DET_W                   320
#define DET_H                   240

/* detection tuning */
#define SCORE_THRESHOLD         0.15F
#define NMS_THRESHOLD           0.50F
#define TOP_K                   10
#define RESIZE_SCALE            1.0F

/* curtain control law */
#define TARGET_DEADBAND         1.5F    /* %  - ignore small movements */
#define TARGET_ALPHA            0.35F   /* EMA smoothing */

/* servo on GPIO4, 50 Hz, powered from the board */
#define SERVO_GPIO              4
#define SERVO_FREQ_HZ           50
#define SERVO_MIN_US            500
#define SERVO_MAX_US            2500
#define SERVO_TIMER_BITS        LEDC_TIMER_14_BIT
#define SERVO_TIME_US           20000
#define SERVO_RAMP_DEG          2.0F    /* max degrees per 20 ms tick */
#define SERVO_TICK_MS           20

/* binary telemetry on UART0 */
#define TELEM_MAGIC0            0xAA
#define TELEM_MAGIC1            0x55
#define TELEM_FRAME             1
#define TELEM_STATUS            2
#define TELEM_BUF_SIZE          (96 * 1024)

static QueueHandle_t s_frame_q;
static volatile bool s_connected = false;
static uvc_host_stream_hdl_t s_stream = NULL;

static jpeg_dec_handle_t s_jpeg = NULL;
static uint8_t *s_rgb = NULL;    /* 320x240, as decoded                 */
static uint8_t *s_rot = NULL;    /* scratch for the rotated view        */
static HumanFaceDetectMSR01 *s_detector = NULL;

/* the camera can be mounted in any orientation, so the upright view is
 * calibrated at runtime: 0 = as-is, 1 = 90 CW, 2 = 180, 3 = 90 CCW */
static int s_rot_mode = -1;
static uint8_t *s_img = NULL;
static int s_img_w = 0;
static int s_img_h = 0;

/* ---- servo + telemetry state ---- */
static volatile int s_target_pct = 50;          /* 0..100 from the face detector */
static volatile float s_servo_angle = 90.0F;
static volatile int s_face_present = 0;
static volatile float s_face_cx = 0, s_face_cy = 0, s_face_w = 0, s_face_h = 0,
                       s_face_score = 0;
static volatile int s_face_rot = 0;
static SemaphoreHandle_t s_mail_mutex = NULL;
static SemaphoreHandle_t s_mail_sem = NULL;
static uint8_t *s_mail_buf = NULL;
static volatile size_t s_mail_len = 0;

static void servo_init(void)
{
    ledc_timer_config_t t = {
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .duty_resolution = SERVO_TIMER_BITS,
        .timer_num = LEDC_TIMER_0,
        .freq_hz = SERVO_FREQ_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    ESP_ERROR_CHECK(ledc_timer_config(&t));

    ledc_channel_config_t c = {
        .gpio_num = SERVO_GPIO,
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .channel = LEDC_CHANNEL_0,
        .intr_type = LEDC_INTR_DISABLE,
        .timer_sel = LEDC_TIMER_0,
        .duty = 0,
        .hpoint = 0,
    };
    ESP_ERROR_CHECK(ledc_channel_config(&c));
}

static void servo_write(float angle)
{
    if (angle < 0) {
        angle = 0;
    }
    if (angle > 180) {
        angle = 180;
    }
    uint32_t us = (uint32_t)(SERVO_MIN_US +
                             (float)(SERVO_MAX_US - SERVO_MIN_US) * angle / 180.0F);
    uint32_t duty = (uint32_t)((uint64_t)us * (1u << 14) / SERVO_TIME_US);
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, duty);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
    s_servo_angle = angle;
}

static void servo_task(void *arg)
{
    float cur = 90.0F;
    servo_write(cur);

    while (1) {
        /* serial commands for manual testing: 0..4 -> target 0/25/50/75/100 */
        uint8_t c;
        while (uart_read_bytes(UART_NUM_0, &c, 1, 0) > 0) {
            if (c >= '0' && c <= '4') {
                s_target_pct = (c - '0') * 25;
                s_face_present = 0;
                ESP_LOGW(TAG, "manual target %d%%", s_target_pct);
            }
        }

        float tgt = (float)s_target_pct * 180.0F / 100.0F;
        if (cur < tgt) {
            cur += SERVO_RAMP_DEG;
            if (cur > tgt) {
                cur = tgt;
            }
        } else if (cur > tgt) {
            cur -= SERVO_RAMP_DEG;
            if (cur < tgt) {
                cur = tgt;
            }
        }
        if (fabsf(cur - s_servo_angle) > 0.01F) {
            servo_write(cur);
        }
        vTaskDelay(pdMS_TO_TICKS(SERVO_TICK_MS));
    }
}

/* copy the latest JPEG into the telemetry mailbox (called from detect task) */
static void mail_publish(const uint8_t *jpg, size_t len)
{
    if (s_mail_buf == NULL || len > TELEM_BUF_SIZE) {
        return;
    }
    xSemaphoreTake(s_mail_mutex, portMAX_DELAY);
    memcpy(s_mail_buf, jpg, len);
    s_mail_len = len;
    xSemaphoreGive(s_mail_mutex);
    xSemaphoreGive(s_mail_sem);
}

/* send one packet: [AA 55][type][len_lo][len_hi][payload] */
static void telem_send(uint8_t type, const uint8_t *payload, size_t len)
{
    if (len > 65000) {
        return;
    }
    uint8_t *tx = (uint8_t *)heap_caps_malloc(len + 5, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (tx == NULL) {
        return;
    }
    tx[0] = TELEM_MAGIC0;
    tx[1] = TELEM_MAGIC1;
    tx[2] = type;
    tx[3] = (uint8_t)(len & 0xFF);
    tx[4] = (uint8_t)(len >> 8);
    memcpy(tx + 5, payload, len);
    uart_write_bytes(UART_NUM_0, tx, len + 5);
    heap_caps_free(tx);
}

static void telemetry_task(void *arg)
{
    uint8_t *tx = (uint8_t *)heap_caps_aligned_alloc(64, TELEM_BUF_SIZE,
                                                     MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    char status[128];
    uint32_t last_seq = 0;

    while (1) {
        bool have_frame = (xSemaphoreTake(s_mail_sem, pdMS_TO_TICKS(300)) == pdPASS);
        size_t len = 0;

        if (have_frame) {
            xSemaphoreTake(s_mail_mutex, portMAX_DELAY);
            len = s_mail_len;
            memcpy(tx, s_mail_buf, len);
            xSemaphoreGive(s_mail_mutex);
        }

        int n;
        if (s_face_present) {
            n = snprintf(status, sizeof(status),
                         "F,%lu,%.2f,%.3f,%.3f,%.3f,%.3f,%d,%.1f,%d",
                         (unsigned long)last_seq, (double)s_face_score,
                         (double)s_face_cx, (double)s_face_cy,
                         (double)s_face_w, (double)s_face_h,
                         (int)s_target_pct, (double)s_servo_angle, (int)s_face_rot);
        } else {
            n = snprintf(status, sizeof(status), "N,%d,%.1f", (int)s_target_pct,
                         (double)s_servo_angle);
        }
        telem_send(TELEM_STATUS, (const uint8_t *)status, (size_t)n);

        if (have_frame && s_face_present) {
            last_seq++;
        }
        if (have_frame && len > 0) {
            telem_send(TELEM_FRAME, tx, len);
        }
    }
}

static void rotate_img(const uint8_t *src, uint8_t *dst, int sw, int sh, int mode)
{
    if (mode == 1) {            /* 90 deg clockwise, dst = sh x sw */
        for (int ny = 0; ny < sw; ny++) {
            for (int nx = 0; nx < sh; nx++) {
                const uint8_t *s = src + ((size_t)(sh - 1 - nx) * sw + ny) * 3;
                uint8_t *d = dst + ((size_t)ny * sh + nx) * 3;
                d[0] = s[0];
                d[1] = s[1];
                d[2] = s[2];
            }
        }
    } else if (mode == 3) {     /* 90 deg counter-clockwise */
        for (int ny = 0; ny < sw; ny++) {
            for (int nx = 0; nx < sh; nx++) {
                const uint8_t *s = src + ((size_t)nx * sw + (sw - 1 - ny)) * 3;
                uint8_t *d = dst + ((size_t)ny * sh + nx) * 3;
                d[0] = s[0];
                d[1] = s[1];
                d[2] = s[2];
            }
        }
    } else {                    /* 180 deg */
        for (int y = 0; y < sh; y++) {
            for (int x = 0; x < sw; x++) {
                const uint8_t *s = src + ((size_t)(sh - 1 - y) * sw + (sw - 1 - x)) * 3;
                uint8_t *d = dst + ((size_t)y * sw + x) * 3;
                d[0] = s[0];
                d[1] = s[1];
                d[2] = s[2];
            }
        }
    }
}

/* produce the upright view for orientation `mode` */
static void make_view(int mode)
{
    if (mode == 0) {
        s_img = s_rgb;
        s_img_w = DET_W;
        s_img_h = DET_H;
        return;
    }
    rotate_img(s_rgb, s_rot, DET_W, DET_H, mode);
    s_img = s_rot;
    if (mode == 2) {
        s_img_w = DET_W;
        s_img_h = DET_H;
    } else {
        s_img_w = DET_H;
        s_img_h = DET_W;
    }
}

/* last reported values (for change suppression) */
static float s_last_cx = -1.0F;
static float s_target = 50.0F;
static int64_t s_last_face_us = 0;

/* ------------------------------------------------------------------ */
/* UVC frame callback: hand the buffer to the detection task           */
/* ------------------------------------------------------------------ */
static bool frame_cb(const uvc_host_frame_t *frame, void *user_ctx)
{
    if (frame == NULL) {
        return true;
    }
    if (xQueueSend(s_frame_q, &frame, 0) != pdPASS) {
        return true;    /* consumer is busy -> drop this frame */
    }
    return false;       /* we will call uvc_host_frame_return() */
}

static void stream_event_cb(const uvc_host_stream_event_data_t *event, void *user_ctx)
{
    if (event->type == UVC_HOST_DEVICE_DISCONNECTED) {
        ESP_LOGW(TAG, "camera disconnected");
        s_connected = false;
    }
}

/* ------------------------------------------------------------------ */
static void usb_lib_task(void *arg)
{
    while (1) {
        uint32_t flags;
        usb_host_lib_handle_events(portMAX_DELAY, &flags);
        if (flags & USB_HOST_LIB_EVENT_FLAGS_NO_CLIENTS) {
            usb_host_device_free_all();
        }
    }
}

/* ------------------------------------------------------------------ */
/* JPEG decode into s_rgb (320x240 RGB888)                             */
/* ------------------------------------------------------------------ */
static bool decode_jpeg(const uint8_t *jpg, size_t len, int *out_w, int *out_h)
{
    jpeg_dec_io_t io = {0};
    jpeg_dec_header_info_t info = {0};

    io.inbuf = (uint8_t *)jpg;
    io.inbuf_len = (int)len;

    if (jpeg_dec_parse_header(s_jpeg, &io, &info) != JPEG_ERR_OK) {
        return false;
    }
    io.outbuf = s_rgb;

    if (jpeg_dec_process(s_jpeg, &io) != JPEG_ERR_OK) {
        return false;
    }

    static bool logged = false;
    if (!logged) {
        ESP_LOGI(TAG, "jpeg header says %dx%d, buffer is %dx%d", info.width, info.height, DET_W, DET_H);
        logged = true;
    }

    /* the decoder is configured with scale = DET_W x DET_H, so the output
     * buffer is always DET_W*DET_H*3 regardless of what the header reports */
    *out_w = DET_W;
    *out_h = DET_H;
    return true;
}

/* ------------------------------------------------------------------ */
/* map the face centre to a curtain position                           */
/* ------------------------------------------------------------------ */
static int face_to_target(float cx, float *smoothed)
{
    float pos = cx * 100.0F;
    *smoothed += TARGET_ALPHA * (pos - *smoothed);
    return (int)(*smoothed + 0.5F);
}


/* pick the best plausible face: ignore boxes so large that they cover the
 * torso/background instead of a head (these appear at a low threshold) */
static dl::detect::result_t *pick_face(std::list<dl::detect::result_t> &res)
{
    dl::detect::result_t *best = NULL;
    for (auto &r : res) {
        float w = (float)(r.box[2] - r.box[0]) / (float)s_img_w;
        float h = (float)(r.box[3] - r.box[1]) / (float)s_img_h;
        if (w > 0.46F || h > 0.56F || w * h > 0.16F) {
            continue;
        }
        if (best == NULL || r.score > best->score) {
            best = &r;
        }
    }
    return best;
}

/* ------------------------------------------------------------------ */
/* debug: dump a small grayscale snapshot of what the detector sees    */
/* ------------------------------------------------------------------ */
static const char B64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

static void dump_snapshot(const int *box = NULL)
{
    const int iw = s_img_w, ih = s_img_h;
    const int sw = iw / 2, sh = ih / 2;
    static uint8_t gray[(DET_W / 2) * (DET_H / 2)];
    for (int y = 0; y < sh; y++) {
        for (int x = 0; x < sw; x++) {
            const uint8_t *p = s_img + ((y * 2) * iw + (x * 2)) * 3;
            gray[y * sw + x] = (uint8_t)((p[0] * 77 + p[1] * 150 + p[2] * 29) >> 8);
        }
    }

    if (box != NULL) {
        int x1 = box[0] / 2, y1 = box[1] / 2, x2 = box[2] / 2, y2 = box[3] / 2;
        for (int t = 0; t < 2; t++) {
            for (int x = x1; x <= x2; x++) {
                if (x >= 0 && x < sw) {
                    if (y1 + t >= 0 && y1 + t < sh) {
                        gray[(y1 + t) * sw + x] = 255;
                    }
                    if (y2 - t >= 0 && y2 - t < sh) {
                        gray[(y2 - t) * sw + x] = 255;
                    }
                }
            }
            for (int y = y1; y <= y2; y++) {
                if (y >= 0 && y < sh) {
                    if (x1 + t >= 0 && x1 + t < sw) {
                        gray[y * sw + x1 + t] = 255;
                    }
                    if (x2 - t >= 0 && x2 - t < sw) {
                        gray[y * sw + x2 - t] = 255;
                    }
                }
            }
        }
    }

    esp_log_level_set("*", ESP_LOG_NONE);
    printf("\n===SNAP_BEGIN %d %d===\n", sw, sh);
    char out[80];
    for (int i = 0; i < sw * sh; i += 57) {
        int chunk = sw * sh - i;
        if (chunk > 57) {
            chunk = 57;
        }
        int col = 0;
        for (int j = 0; j < chunk; j += 3) {
            uint32_t v = (uint32_t)gray[i + j] << 16;
            if (j + 1 < chunk) {
                v |= (uint32_t)gray[i + j + 1] << 8;
            }
            if (j + 2 < chunk) {
                v |= (uint32_t)gray[i + j + 2];
            }
            out[col++] = B64[(v >> 18) & 0x3F];
            out[col++] = B64[(v >> 12) & 0x3F];
            out[col++] = (j + 1 < chunk) ? B64[(v >> 6) & 0x3F] : '=';
            out[col++] = (j + 2 < chunk) ? B64[v & 0x3F] : '=';
        }
        out[col] = 0;
        printf("%s\n", out);
        if ((i / 57) % 32 == 31) {
            fflush(stdout);
            vTaskDelay(pdMS_TO_TICKS(2));
        }
    }
    printf("===SNAP_END===\n");
    fflush(stdout);
    esp_log_level_set("*", ESP_LOG_INFO);
}

/* ------------------------------------------------------------------ */
/* detection task                                                      */
/* ------------------------------------------------------------------ */
static void detect_task(void *arg)
{
    uint32_t seq = 0;
    int64_t last_print = 0;

    /* context self test: same inference, but from this task and after USB is up */
    {
        int64_t a = esp_timer_get_time();
        std::list<dl::detect::result_t> &r =
            s_detector->infer((uint8_t *)TEST_IMG_RGB, {TEST_IMG_H, TEST_IMG_W, 3});
        int64_t b = esp_timer_get_time();
        ESP_LOGI(TAG, "TASK SELFTEST: %u face(s) in %lld ms, internal %u KB free",
                 (unsigned)r.size(), (long long)((b - a) / 1000),
                 (unsigned)(heap_caps_get_free_size(MALLOC_CAP_INTERNAL) / 1024));
    }

    while (1) {
        uvc_host_frame_t *frame = NULL;
        if (xQueueReceive(s_frame_q, &frame, pdMS_TO_TICKS(1000)) != pdPASS) {
            continue;
        }

        /* keep only the newest frame to minimise latency */
        uvc_host_frame_t *newer = NULL;
        while (xQueueReceive(s_frame_q, &newer, 0) == pdPASS) {
            uvc_host_frame_return(s_stream, frame);
            frame = newer;
        }

        int64_t t0 = esp_timer_get_time();
        int w = 0, h = 0;
        /* hand a copy of the JPEG to the PC viewer before decoding */
        mail_publish(frame->data, frame->data_len);
        bool ok = decode_jpeg(frame->data, frame->data_len, &w, &h);
        /* the USB buffer is copied out, give it back immediately */
        uvc_host_frame_return(s_stream, frame);
        if (!ok) {
            ESP_LOGW(TAG, "jpeg decode failed");
            continue;
        }

        int64_t t1 = esp_timer_get_time();

        /* if the mounting orientation is not known yet, try all four until
         * one of them produces a face, then keep using it */
        static dl::detect::result_t *best = NULL;
        std::list<dl::detect::result_t> *results = NULL;

        if (s_rot_mode < 0) {
            for (int m = 0; m < 4; m++) {
                make_view(m);
                results = &s_detector->infer((uint8_t *)s_img, {s_img_h, s_img_w, 3});
                best = pick_face(*results);
                if (best != NULL) {
                    s_rot_mode = m;
                    ESP_LOGI(TAG, "orientation locked: %d (0=as-is 1=CW 2=180 3=CCW)", m);
                    break;
                }
            }
            if (s_rot_mode < 0) {
                make_view(0);
            }
        } else {
            make_view(s_rot_mode);
            results = &s_detector->infer((uint8_t *)s_img, {s_img_h, s_img_w, 3});
            best = pick_face(*results);
        }
        int64_t t2 = esp_timer_get_time();

        seq++;

        int64_t now = esp_timer_get_time();
        if (best != NULL) {
            float x1 = (float)best->box[0] / (float)s_img_w;
            float y1 = (float)best->box[1] / (float)s_img_h;
            float x2 = (float)best->box[2] / (float)s_img_w;
            float y2 = (float)best->box[3] / (float)s_img_h;
            float cx = (x1 + x2) * 0.5F;
            float cy = (y1 + y2) * 0.5F;

            int target = face_to_target(cx, &s_target);

            s_target_pct = target;
            s_face_score = best->score;
            s_face_cx = cx;
            s_face_cy = cy;
            s_face_w = x2 - x1;
            s_face_h = y2 - y1;
            s_face_rot = s_rot_mode;
            s_face_present = 1;

            bool moved = (s_last_cx < 0.0F) || (fabsf(cx - s_last_cx) > 0.005F);
            if (moved || (now - last_print) > 500000) {
                printf("FACE,%lu,%.2f,%.3f,%.3f,%.3f,%.3f,%d,%d,%d\n",
                       (unsigned long)seq, best->score, cx, cy,
                       x2 - x1, y2 - y1, target,
                       (int)((t2 - t0) / 1000), s_rot_mode);
                fflush(stdout);
                s_last_cx = cx;
                last_print = now;
            }
            ESP_LOGI(TAG, "decode %lldms infer %lldms  box %d,%d %d,%d",
                     (long long)((t1 - t0) / 1000), (long long)((t2 - t1) / 1000),
                     best->box[0], best->box[1], best->box[2], best->box[3]);

            s_last_face_us = now;
        } else {
            s_face_present = 0;
            if ((now - last_print) > 1000000) {
                printf("NOFACE,%lu,%d\n", (unsigned long)seq, (int)(s_target + 0.5F));
                fflush(stdout);
                last_print = now;
            }
            if (seq % 10 == 0) {
                ESP_LOGI(TAG, "no face (decode %lldms infer %lldms, rot %d)",
                         (long long)((t1 - t0) / 1000), (long long)((t2 - t1) / 1000),
                         s_rot_mode);
            }
            /* if a face was being tracked and then vanished, the camera may
             * have been moved: re-run the orientation calibration */
            if (s_rot_mode >= 0 && s_last_face_us != 0 && (now - s_last_face_us) > 4000000) {
                ESP_LOGW(TAG, "face lost for 4s, re-calibrating orientation");
                s_rot_mode = -1;
                s_last_face_us = 0;
            }
        }
    }
}

/* ------------------------------------------------------------------ */
/* open the stream, retrying until frames actually arrive              */
/* ------------------------------------------------------------------ */
static void stream_task(void *arg)
{
    uvc_host_stream_config_t *cfg = (uvc_host_stream_config_t *)arg;
    esp_err_t err = uvc_host_stream_open(cfg, pdMS_TO_TICKS(5000), &s_stream);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "stream open failed: %s", esp_err_to_name(err));
        vTaskDelete(NULL);
        return;
    }

    int restarts = 0;
    while (s_connected) {
        if (uvc_host_stream_start(s_stream) != ESP_OK) {
            break;
        }
        uvc_host_frame_t *probe = NULL;
        if (xQueueReceive(s_frame_q, &probe, pdMS_TO_TICKS(2500)) == pdPASS) {
            /* push it back so the detector sees it */
            xQueueSendToFront(s_frame_q, &probe, 0);
            ESP_LOGI(TAG, "stream running (restarts=%d)", restarts);
            break;
        }
        restarts++;
        ESP_LOGW(TAG, "no frame yet, restarting stream (attempt %d)", restarts);
        uvc_host_stream_stop(s_stream);
        vTaskDelay(pdMS_TO_TICKS(500));
        if (restarts >= 10) {
            ESP_LOGE(TAG, "giving up");
            break;
        }
    }
    vTaskDelete(NULL);
}

/* ------------------------------------------------------------------ */
static void uvc_event_cb(const uvc_host_driver_event_data_t *event, void *user_ctx)
{
    if (event->type != UVC_HOST_DRIVER_EVENT_DEVICE_CONNECTED) {
        return;
    }

    uint8_t stream_index = event->device_connected.uvc_stream_index;
    size_t num = event->device_connected.frame_info_num;
    uint8_t addr = event->device_connected.dev_addr;

    ESP_LOGI(TAG, "UVC camera connected (addr=%u, stream=%u, formats=%u)",
             addr, stream_index, (unsigned)num);

    uvc_host_frame_info_t *list = (uvc_host_frame_info_t *)calloc(num, sizeof(uvc_host_frame_info_t));
    size_t list_size = num;
    if (list == NULL ||
            uvc_host_get_frame_list(addr, stream_index,
                                    (uvc_host_frame_info_t (*)[])list, &list_size) != ESP_OK) {
        free(list);
        return;
    }

    int pick = -1;
    for (size_t i = 0; i < list_size; i++) {
        if (list[i].format == UVC_VS_FORMAT_MJPEG && list[i].h_res == 640 && list[i].v_res == 480) {
            pick = (int)i;
            break;
        }
    }
    if (pick < 0) {
        for (size_t i = 0; i < list_size; i++) {
            if (list[i].format == UVC_VS_FORMAT_MJPEG) {
                pick = (int)i;
                break;
            }
        }
    }
    if (pick < 0) {
        ESP_LOGE(TAG, "no MJPEG format on this camera");
        free(list);
        return;
    }

    static uvc_host_stream_config_t cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.event_cb = stream_event_cb;
    cfg.frame_cb = frame_cb;
    cfg.user_ctx = s_frame_q;
    cfg.usb.vid = UVC_HOST_ANY_VID;
    cfg.usb.pid = UVC_HOST_ANY_PID;
    cfg.usb.uvc_stream_index = stream_index;
    cfg.vs_format.h_res = list[pick].h_res;
    cfg.vs_format.v_res = list[pick].v_res;
    cfg.vs_format.fps = (list[pick].default_interval != 0)
                        ? 10000000.0F / (float)list[pick].default_interval : 25.0F;
    cfg.vs_format.format = UVC_VS_FORMAT_MJPEG;
    cfg.advanced.number_of_frame_buffers = FRAME_BUFFERS;
    cfg.advanced.frame_size = 96 * 1024;   /* MJPEG frames are 16-30 KB here */
    cfg.advanced.number_of_urbs = 4;
    cfg.advanced.urb_size = 10 * 1024;

    ESP_LOGI(TAG, "using %ux%u @ %.1f fps MJPEG",
             list[pick].h_res, list[pick].v_res, cfg.vs_format.fps);
    free(list);

    s_connected = true;
    xTaskCreatePinnedToCore(stream_task, "uvc_stream", 6 * 1024,
                            (void *)&cfg, USB_HOST_PRIORITY - 2, NULL, tskNO_AFFINITY);
}

/* ------------------------------------------------------------------ */
extern "C" void app_main(void)
{
    esp_err_t uerr = uart_driver_install(UART_NUM_0, 4096, 8192, 0, NULL, 0);
    ESP_LOGI(TAG, "uart driver install: %s", esp_err_to_name(uerr));
    uart_set_baudrate(UART_NUM_0, 921600);

    s_frame_q = xQueueCreate(STREAM_QUEUE_LEN, sizeof(uvc_host_frame_t *));

    /* JPEG decoder: 640x480 -> 320x240 RGB888 */
    jpeg_dec_config_t jcfg = DEFAULT_JPEG_DEC_CONFIG();
    jcfg.output_type = JPEG_PIXEL_FORMAT_RGB888;
    jcfg.scale.width = DET_W;
    jcfg.scale.height = DET_H;
    if (jpeg_dec_open(&jcfg, &s_jpeg) != JPEG_ERR_OK) {
        ESP_LOGE(TAG, "jpeg decoder init failed");
        return;
    }
    int outbuf_len = 0;
    jpeg_dec_get_outbuf_len(s_jpeg, &outbuf_len);
    size_t rgb_size = (size_t)DET_W * DET_H * 3;
    if (outbuf_len > (int)rgb_size) {
        rgb_size = (size_t)outbuf_len;
    }
    ESP_LOGI(TAG, "jpeg outbuf_len=%d, allocating %u bytes", outbuf_len, (unsigned)rgb_size);

    s_rgb = (uint8_t *)heap_caps_aligned_alloc(64, rgb_size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (s_rgb == NULL) {
        ESP_LOGE(TAG, "no memory for decoded frame");
        return;
    }
    ESP_LOGI(TAG, "RGB buffer at %p (internal=%d)", s_rgb,
             esp_ptr_internal(s_rgb) ? 1 : 0);

    s_rot = (uint8_t *)heap_caps_aligned_alloc(64, rgb_size, MALLOC_CAP_SPIRAM);
    if (s_rot == NULL) {
        ESP_LOGE(TAG, "no memory for rotated frame");
        return;
    }

    ESP_LOGI(TAG, "init face detector ...");
    s_detector = new HumanFaceDetectMSR01(SCORE_THRESHOLD, NMS_THRESHOLD, TOP_K, RESIZE_SCALE);
    ESP_LOGI(TAG, "face detector ready, PSRAM free %u KB",
             (unsigned)(heap_caps_get_free_size(MALLOC_CAP_SPIRAM) / 1024));

    /* --- self test on a known-good 320x240 face image --- */
    {
        int64_t a = esp_timer_get_time();
        std::list<dl::detect::result_t> &r =
            s_detector->infer((uint8_t *)TEST_IMG_RGB, {TEST_IMG_H, TEST_IMG_W, 3});
        int64_t b = esp_timer_get_time();
        ESP_LOGI(TAG, "SELFTEST: %u face(s) in %lld ms", (unsigned)r.size(),
                 (long long)((b - a) / 1000));
        for (auto &x : r) {
            ESP_LOGI(TAG, "SELFTEST   box [%d,%d,%d,%d] score %.2f",
                     x.box[0], x.box[1], x.box[2], x.box[3], x.score);
        }
    }

    /* servo + PC telemetry */
    s_mail_mutex = xSemaphoreCreateMutex();
    s_mail_sem = xSemaphoreCreateBinary();
    s_mail_buf = (uint8_t *)heap_caps_aligned_alloc(64, TELEM_BUF_SIZE,
                                                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    servo_init();
    xTaskCreatePinnedToCore(servo_task, "servo", 4096, NULL, 4, NULL, 0);
    xTaskCreatePinnedToCore(telemetry_task, "telem", 8192, NULL, 3, NULL, 0);

    xTaskCreatePinnedToCore(detect_task, "detect", 16 * 1024, NULL, 5, NULL, 1);

    const usb_host_config_t host_config = {
        .skip_phy_setup = false,
        .intr_flags = ESP_INTR_FLAG_LOWMED,
    };
    ESP_ERROR_CHECK(usb_host_install(&host_config));
    xTaskCreatePinnedToCore(usb_lib_task, "usb_lib", 4096, NULL,
                            USB_HOST_PRIORITY, NULL, tskNO_AFFINITY);

    const uvc_host_driver_config_t uvc_cfg = {
        .driver_task_stack_size = 4 * 1024,
        .driver_task_priority = USB_HOST_PRIORITY + 1,
        .xCoreID = tskNO_AFFINITY,
        .create_background_task = true,
        .event_cb = uvc_event_cb,
        .user_ctx = NULL,
    };
    ESP_ERROR_CHECK(uvc_host_install(&uvc_cfg));

    while (1) {
        vTaskDelay(pdMS_TO_TICKS(5000));
    }
}






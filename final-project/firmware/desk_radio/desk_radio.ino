#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <Preferences.h>

#include <TFT_eSPI.h>
#include <lvgl.h>

#include "config.h"

LV_FONT_DECLARE(cjk10);
LV_FONT_DECLARE(cjk12);
LV_FONT_DECLARE(cjk14);
LV_FONT_DECLARE(cjk16);

LV_IMG_DECLARE(weather_sun);
LV_IMG_DECLARE(weather_partly);
LV_IMG_DECLARE(weather_cloud);
LV_IMG_DECLARE(weather_rain);
LV_IMG_DECLARE(weather_snow);
LV_IMG_DECLARE(weather_storm);

static TFT_eSPI tft = TFT_eSPI();
static lv_disp_draw_buf_t draw_buf;
static lv_color_t disp_buf[160 * 20];
static lv_disp_drv_t disp_drv;

static lv_obj_t *page_data;
static lv_obj_t *page_amb;

// data page objects
static lv_obj_t *data_time;
static lv_obj_t *data_date;
static lv_obj_t *data_week;
static lv_obj_t *data_countdown;
static lv_obj_t *data_countdown_bg;
static lv_obj_t *data_weather_text;
static lv_obj_t *data_weather_icon;
static lv_obj_t *data_wifi_icon;
static lv_obj_t *data_schedule_title;
static lv_obj_t *data_schedule_hl;
static lv_obj_t *data_schedule_row[2];
static lv_obj_t *data_song;
static lv_obj_t *data_progress;
static lv_obj_t *data_lyric_cur;
static lv_obj_t *data_lyric_next1;
static lv_obj_t *data_sun;
static lv_obj_t *data_cloud[3];
static lv_obj_t *data_wallpaper;
static lv_img_dsc_t data_wallpaper_dsc;
static uint8_t wallpaper_pixels[160 * 128 * 2];
static bool data_wallpaper_visible = false;

// ambiance page objects
static lv_obj_t *amb_cover;
static lv_img_dsc_t amb_cover_dsc;
static uint8_t cover_in[80 * 64 * 2];
static uint8_t cover_pixels[160 * 128 * 2];
static lv_obj_t *amb_sun;
static lv_obj_t *amb_cloud[3];
static lv_obj_t *amb_song;
static lv_obj_t *amb_artist;
static lv_obj_t *amb_time;
static lv_obj_t *amb_lyric_cur;
static lv_obj_t *amb_lyric_next1;
static lv_obj_t *amb_lyric_next2;
static lv_obj_t *amb_progress;
static lv_obj_t *amb_time_progress;

static int current_page = 0;
static long last_page_rev = -1;
static unsigned long last_poll_ms = 0;
static unsigned long last_wifi_ms = 0;
static int last_weather_code = -999;

static Preferences wifiPrefs;
static String wifi_ssid;
static String wifi_password;
static String wifi_api_base;
static String wifi_token;
static bool wifi_has_creds = false;
static WiFiUDP lan_discovery;
static bool lan_discovery_started = false;
static bool lan_discovery_reported = false;
static void start_lan_discovery();
static bool wifi_enabled = false;
static bool wifi_mode = false;
static String wifi_cover_key;
static int wifi_cover_rev = -1;
static int wifi_wallpaper_rev = -999;

#if PAGE_BUTTON_PIN >= 0
static bool button_was_down = false;
static unsigned long last_button_ms = 0;
#endif

static void flush_cb(lv_disp_drv_t *drv, const lv_area_t *area, lv_color_t *color_p)
{
    uint32_t w = (uint32_t)(area->x2 - area->x1 + 1);
    uint32_t h = (uint32_t)(area->y2 - area->y1 + 1);
    tft.startWrite();
    tft.setAddrWindow(area->x1, area->y1, w, h);
    tft.pushColors((uint16_t *)color_p, w * h, true);
    tft.endWrite();
    lv_disp_flush_ready(drv);
}

static lv_obj_t *make_page(void)
{
    lv_obj_t *p = lv_obj_create(lv_scr_act());
    lv_obj_set_pos(p, 0, 0);
    lv_obj_set_size(p, 160, 128);
    lv_obj_set_style_bg_opa(p, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(p, 0, 0);
    lv_obj_set_style_pad_all(p, 0, 0);
    lv_obj_clear_flag(p, LV_OBJ_FLAG_SCROLLABLE);
    return p;
}

static lv_obj_t *make_label(lv_obj_t *parent, const char *text,
                            const lv_font_t *font, uint32_t color,
                            int x, int y, int w, int h,
                            lv_label_long_mode_t mode)
{
    lv_obj_t *l = lv_label_create(parent);
    lv_label_set_text(l, text);
    lv_obj_set_style_text_font(l, font, 0);
    lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
    lv_obj_set_pos(l, x, y);
    lv_obj_set_size(l, w, h);
    if (mode == LV_LABEL_LONG_DOT) {
        // Ellipsis labels become marquee labels. LVGL only scrolls when the
        // text is actually wider than the label box.
        mode = LV_LABEL_LONG_SCROLL_CIRCULAR;
    }
    lv_label_set_long_mode(l, mode);
    return l;
}

static lv_obj_t *make_rect(lv_obj_t *parent, int x, int y, int w, int h,
                           uint32_t color, int radius)
{
    lv_obj_t *o = lv_obj_create(parent);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_obj_set_style_bg_color(o, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(o, 0, 0);
    lv_obj_set_style_radius(o, radius, 0);
    lv_obj_set_style_pad_all(o, 0, 0);
    lv_obj_clear_flag(o, LV_OBJ_FLAG_SCROLLABLE);
    return o;
}

static lv_obj_t *make_blob(lv_obj_t *parent, int x, int y, int w, int h,
                           uint32_t color, lv_opa_t opa)
{
    lv_obj_t *o = lv_obj_create(parent);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_obj_set_style_radius(o, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_color(o, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(o, opa, 0);
    lv_obj_set_style_border_width(o, 0, 0);
    lv_obj_clear_flag(o, LV_OBJ_FLAG_SCROLLABLE);
    return o;
}

static void set_text(lv_obj_t *label, const String &text)
{
    const char *current = lv_label_get_text(label);
    if (current != NULL && strcmp(current, text.c_str()) == 0) {
        return;
    }
    lv_label_set_text(label, text.c_str());
}

static const lv_img_dsc_t *weather_icon_for(int code)
{
    if (code == 0) return &weather_sun;
    if (code == 1 || code == 2) return &weather_partly;
    if (code == 3 || code == 45 || code == 48) return &weather_cloud;
    if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82)) return &weather_rain;
    if ((code >= 71 && code <= 77) || (code >= 85 && code <= 86)) return &weather_snow;
    if (code >= 95) return &weather_storm;
    return &weather_cloud;
}

static int progress_value(float pos, float duration)
{
    if (duration <= 0.0F) return 0;
    float p = pos / duration * 1000.0F;
    if (p < 0) p = 0;
    if (p > 1000) p = 1000;
    return (int)(p + 0.5F);
}

static void show_page(int page)
{
    if (page < 0 || page > 1) return;
    current_page = page;
    Serial.print("display page: ");
    Serial.println(page == 0 ? "data" : "ambiance");
    if (page == 0) {
        lv_obj_clear_flag(page_data, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(page_amb, LV_OBJ_FLAG_HIDDEN);
    } else {
        lv_obj_add_flag(page_data, LV_OBJ_FLAG_HIDDEN);
        lv_obj_clear_flag(page_amb, LV_OBJ_FLAG_HIDDEN);
    }
    lv_obj_invalidate(lv_scr_act());
}

static void apply_weather_style(int code)
{
    if (code == last_weather_code) return;
    last_weather_code = code;
    lv_img_set_src(data_weather_icon, weather_icon_for(code));

    uint32_t top = 0x0B1B3A;
    uint32_t bottom = 0x1E3F62;
    bool sun = false;
    bool clouds = true;
    if (code == 0) {
        top = 0x12304A; bottom = 0x2B5E7A; sun = true; clouds = false;
    } else if (code == 1 || code == 2) {
        top = 0x0E2238; bottom = 0x284A67; sun = true; clouds = true;
    } else if (code == 3 || code == 45 || code == 48) {
        top = 0x0B1B3A; bottom = 0x1E3F62; sun = false; clouds = true;
    } else if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82)) {
        top = 0x071725; bottom = 0x173A52; sun = false; clouds = true;
    } else if ((code >= 71 && code <= 77) || (code >= 85 && code <= 86)) {
        top = 0x0E2238; bottom = 0x2A4A66; sun = false; clouds = true;
    } else if (code >= 95) {
        top = 0x060D18; bottom = 0x1A2A3A; sun = false; clouds = true;
    }
    lv_obj_set_style_bg_color(page_amb, lv_color_hex(top), 0);
    lv_obj_set_style_bg_grad_color(page_amb, lv_color_hex(bottom), 0);

    // A dimmer version of the same weather atmosphere behind the data page.
    uint32_t data_bottom = 0x162B42;
    if (code == 0) {
        data_bottom = 0x1C3A50;
    } else if (code == 1 || code == 2) {
        data_bottom = 0x183047;
    } else if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82)) {
        data_bottom = 0x0F2233;
    } else if ((code >= 71 && code <= 77) || (code >= 85 && code <= 86)) {
        data_bottom = 0x1A3045;
    } else if (code >= 95) {
        data_bottom = 0x0B1422;
    }
    lv_obj_set_style_bg_color(page_data, lv_color_hex(0x0E1726), 0);
    lv_obj_set_style_bg_grad_color(page_data, lv_color_hex(data_bottom), 0);

    if (sun) {
        lv_obj_clear_flag(amb_sun, LV_OBJ_FLAG_HIDDEN);
    } else {
        lv_obj_add_flag(amb_sun, LV_OBJ_FLAG_HIDDEN);
    }
    for (int i = 0; i < 3; i++) {
        if (clouds) {
            lv_obj_clear_flag(amb_cloud[i], LV_OBJ_FLAG_HIDDEN);
        } else {
            lv_obj_add_flag(amb_cloud[i], LV_OBJ_FLAG_HIDDEN);
        }
    }
    if (!data_wallpaper_visible) {
        if (data_sun) {
            if (sun) lv_obj_clear_flag(data_sun, LV_OBJ_FLAG_HIDDEN);
            else lv_obj_add_flag(data_sun, LV_OBJ_FLAG_HIDDEN);
        }
        for (int i = 0; i < 3; i++) {
            if (data_cloud[i]) {
                if (clouds) lv_obj_clear_flag(data_cloud[i], LV_OBJ_FLAG_HIDDEN);
                else lv_obj_add_flag(data_cloud[i], LV_OBJ_FLAG_HIDDEN);
            }
        }
    }
}

static void create_ui(void)
{
    lv_obj_t *scr = lv_scr_act();
    lv_obj_set_style_bg_color(scr, lv_color_hex(0x0E1726), 0);
    lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);

    page_data = make_page();
    page_amb = make_page();

    // ------------------------------------------------------------------
    // data page
    // ------------------------------------------------------------------
    lv_obj_t *p = page_data;
    lv_obj_set_style_bg_color(p, lv_color_hex(0x0E1726), 0);
    lv_obj_set_style_bg_grad_color(p, lv_color_hex(0x162B42), 0);
    lv_obj_set_style_bg_grad_dir(p, LV_GRAD_DIR_VER, 0);
    lv_obj_set_style_bg_opa(p, LV_OPA_COVER, 0);

    memset(wallpaper_pixels, 0, sizeof(wallpaper_pixels));
    data_wallpaper_dsc.header.always_zero = 0;
    data_wallpaper_dsc.header.reserved = 0;
    data_wallpaper_dsc.header.cf = LV_IMG_CF_TRUE_COLOR;
    data_wallpaper_dsc.header.w = 160;
    data_wallpaper_dsc.header.h = 128;
    data_wallpaper_dsc.data_size = sizeof(wallpaper_pixels);
    data_wallpaper_dsc.data = wallpaper_pixels;
    data_wallpaper = lv_img_create(p);
    lv_img_set_src(data_wallpaper, &data_wallpaper_dsc);
    lv_obj_set_pos(data_wallpaper, 0, 0);
    lv_obj_add_flag(data_wallpaper, LV_OBJ_FLAG_HIDDEN);

    // Low-opacity weather shapes behind the data-page content.
    data_sun = make_blob(p, 118, 45, 40, 40, 0xFFD68A, LV_OPA_10);
    data_cloud[0] = make_blob(p, 78, 57, 62, 18, 0xC0D8F2, LV_OPA_10);
    data_cloud[1] = make_blob(p, 8, 73, 60, 18, 0xB8D0EA, LV_OPA_10);
    data_cloud[2] = make_blob(p, 108, 79, 46, 16, 0xB8D0EA, LV_OPA_10);

    data_time = make_label(p, "--:--", &lv_font_montserrat_16, 0xF2F4F8,
                           4, 0, 52, 21, LV_LABEL_LONG_CLIP);
    data_date = make_label(p, "云村小站", &cjk12, 0x9FB0C7,
                           4, 20, 60, 15, LV_LABEL_LONG_DOT);

    data_week = make_label(p, "第--周", &cjk12, 0x5B9BFF,
                           56, 2, 40, 15, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(data_week, LV_TEXT_ALIGN_CENTER, 0);

    data_countdown_bg = make_rect(p, 66, 19, 58, 16, 0x22C55E, 4);
    lv_obj_add_flag(data_countdown_bg, LV_OBJ_FLAG_HIDDEN);
    data_countdown = make_label(p, "下节 --", &cjk12, 0x9FB0C7,
                                67, 20, 56, 14, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(data_countdown, LV_TEXT_ALIGN_CENTER, 0);

    data_weather_text = make_label(p, "天气", &cjk12, 0xF2F4F8,
                                   98, 3, 60, 15, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(data_weather_text, LV_TEXT_ALIGN_RIGHT, 0);

    data_weather_icon = lv_img_create(p);
    lv_img_set_src(data_weather_icon, &weather_cloud);
    lv_obj_set_pos(data_weather_icon, 126, 20);

#if USE_SERIAL_LINK
    data_wifi_icon = make_label(p, LV_SYMBOL_USB, &lv_font_montserrat_10, 0x9FB0C7,
                                148, 20, 12, 14, LV_LABEL_LONG_CLIP);
#else
    data_wifi_icon = make_label(p, LV_SYMBOL_WIFI, &lv_font_montserrat_10, 0x9FB0C7,
                                148, 20, 12, 14, LV_LABEL_LONG_CLIP);
#endif


    data_schedule_title = make_label(p, "今日日程", &cjk12, 0x5B9BFF,
                                     4, 37, 50, 15, LV_LABEL_LONG_DOT);
    data_song = make_label(p, "晴天 / 周杰伦", &cjk12, 0xF2F4F8,
                           64, 37, 94, 16, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(data_song, LV_TEXT_ALIGN_RIGHT, 0);

    data_schedule_hl = make_rect(p, 3, 53, 154, 16, 0x22C55E, 3);
    lv_obj_add_flag(data_schedule_hl, LV_OBJ_FLAG_HIDDEN);
    for (int i = 0; i < 2; i++) {
        data_schedule_row[i] = make_label(p, "", &cjk12, 0xF2F4F8,
                                          4, 55 + i * 17, 152, 15, LV_LABEL_LONG_DOT);
    }

    data_progress = lv_bar_create(p);
    lv_obj_set_pos(data_progress, 4, 90);
    lv_obj_set_size(data_progress, 152, 2);
    lv_bar_set_range(data_progress, 0, 1000);
    lv_obj_set_style_bg_color(data_progress, lv_color_hex(0x334A63), LV_PART_MAIN);
    lv_obj_set_style_bg_color(data_progress, lv_color_hex(0x5B9BFF), LV_PART_INDICATOR);

    data_lyric_cur = make_label(p, "连接服务器中", &cjk14, 0x5B9BFF,
                                4, 96, 152, 16, LV_LABEL_LONG_DOT);
    data_lyric_next1 = make_label(p, "", &cjk10, 0xF2F4F8,
                                  4, 112, 152, 13, LV_LABEL_LONG_DOT);

    // ------------------------------------------------------------------
    // ambiance page
    // ------------------------------------------------------------------
    p = page_amb;
    lv_obj_set_style_bg_color(p, lv_color_hex(0x0B1B3A), 0);
    lv_obj_set_style_bg_grad_color(p, lv_color_hex(0x1E3F62), 0);
    lv_obj_set_style_bg_grad_dir(p, LV_GRAD_DIR_VER, 0);
    lv_obj_set_style_bg_opa(p, LV_OPA_COVER, 0);

    amb_sun = make_blob(p, 118, 12, 42, 42, 0xFFD68A, LV_OPA_20);
    amb_cloud[0] = make_blob(p, 80, 33, 62, 18, 0xC0D8F2, LV_OPA_20);
    amb_cloud[1] = make_blob(p, 14, 55, 60, 18, 0xB8D0EA, LV_OPA_20);
    amb_cloud[2] = make_blob(p, 112, 52, 46, 16, 0xB8D0EA, LV_OPA_20);

    memset(cover_pixels, 0, sizeof(cover_pixels));
    amb_cover_dsc.header.always_zero = 0;
    amb_cover_dsc.header.reserved = 0;
    amb_cover_dsc.header.cf = LV_IMG_CF_TRUE_COLOR;
    amb_cover_dsc.header.w = 160;
    amb_cover_dsc.header.h = 128;
    amb_cover_dsc.data_size = sizeof(cover_pixels);
    amb_cover_dsc.data = cover_pixels;
    amb_cover = lv_img_create(p);
    lv_img_set_src(amb_cover, &amb_cover_dsc);
    lv_obj_set_pos(amb_cover, 0, 0);
    lv_obj_add_flag(amb_cover, LV_OBJ_FLAG_HIDDEN);

    amb_song = make_label(p, "未连接", &cjk14, 0xFFFFFF,
                          6, 2, 110, 16, LV_LABEL_LONG_DOT);
    amb_artist = make_label(p, "", &cjk12, 0xB8CBE6,
                            6, 18, 110, 15, LV_LABEL_LONG_DOT);
    amb_time = make_label(p, "--:--", &lv_font_montserrat_10, 0xDCE8FA,
                          112, 2, 44, 14, LV_LABEL_LONG_CLIP);
    lv_obj_set_style_text_align(amb_time, LV_TEXT_ALIGN_RIGHT, 0);

    amb_lyric_cur = make_label(p, "连接服务器中", &cjk16, 0xA8D4FF,
                               4, 38, 152, 20, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(amb_lyric_cur, LV_TEXT_ALIGN_CENTER, 0);
    amb_lyric_next1 = make_label(p, "", &cjk10, 0xDCE8FA,
                                 4, 68, 152, 13, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(amb_lyric_next1, LV_TEXT_ALIGN_CENTER, 0);
    amb_lyric_next2 = make_label(p, "", &cjk10, 0xBCD0EA,
                                 4, 82, 152, 13, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(amb_lyric_next2, LV_TEXT_ALIGN_CENTER, 0);

    amb_progress = lv_bar_create(p);
    lv_obj_set_pos(amb_progress, 6, 104);
    lv_obj_set_size(amb_progress, 148, 2);
    lv_bar_set_range(amb_progress, 0, 1000);
    lv_obj_set_style_bg_color(amb_progress, lv_color_hex(0x5A6E8C), LV_PART_MAIN);
    lv_obj_set_style_bg_color(amb_progress, lv_color_hex(0x78B4FF), LV_PART_INDICATOR);

    amb_time_progress = make_label(p, "0:00 / 0:00", &lv_font_montserrat_10, 0x9FB0C7,
                                    96, 112, 58, 14, LV_LABEL_LONG_CLIP);
    lv_obj_set_style_text_align(amb_time_progress, LV_TEXT_ALIGN_RIGHT, 0);

    lv_obj_add_flag(page_amb, LV_OBJ_FLAG_HIDDEN);
    show_page(0);
}

static String default_api_base()
{
    String url = String(API_URL);
    int idx = url.lastIndexOf("/api/state");
    if (idx > 0) return url.substring(0, idx);
    return url;
}

static bool connect_wifi_creds(const String &ssid, const String &password, unsigned long timeout_ms)
{
    if (WiFi.status() == WL_CONNECTED && WiFi.SSID() == ssid) return true;
    WiFi.mode(WIFI_STA);
    // Battery-backed boards can brown out during a full-power WiFi transmit
    // burst. 8.5dBm is plenty indoors and keeps the current spike lower.
    WiFi.setSleep(true);
    WiFi.setTxPower(WIFI_POWER_8_5dBm);
    WiFi.disconnect();
    delay(80);
    WiFi.begin(ssid.c_str(), password.c_str());
    unsigned long start = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - start < timeout_ms) {
        lv_timer_handler();
        delay(20);
    }
    if (WiFi.status() == WL_CONNECTED) {
        Serial.print("WiFi connected, IP: ");
        Serial.println(WiFi.localIP());
        start_lan_discovery();
        return true;
    }
    Serial.println("WiFi connect timeout");
    return false;
}

static void connect_wifi(unsigned long timeout_ms)
{
    connect_wifi_creds(wifi_mode && wifi_has_creds ? wifi_ssid : String(WIFI_SSID),
                       wifi_mode && wifi_has_creds ? wifi_password : String(WIFI_PASSWORD),
                       timeout_ms);
}

static bool http_begin(HTTPClient &http, WiFiClient &plain, WiFiClientSecure &secure, const String &url)
{
    if (url.startsWith("https://")) {
        secure.setInsecure();  // public tunnel terminates TLS; token protects the API
        return http.begin(secure, url);
    }
    return http.begin(plain, url);
}

static void http_add_token(HTTPClient &http, const String &url)
{
    // LAN requests are accepted only with this per-install token too.
    if (wifi_token.length() > 0) {
        http.addHeader("X-Device-Token", wifi_token);
    }
    http.addHeader("X-Device-Link", "wifi");
    http.addHeader("ngrok-skip-browser-warning", "1");
}

static void load_wifi_config()
{
    wifi_ssid = "";
    wifi_password = "";
    wifi_api_base = "";
    wifi_token = "";
    wifiPrefs.begin("yuncun", true);
    wifi_ssid = wifiPrefs.getString("ssid", "");
    wifi_password = wifiPrefs.getString("pass", "");
    wifi_api_base = wifiPrefs.getString("api", "");
    wifi_token = wifiPrefs.getString("token", "");
    wifi_enabled = wifiPrefs.getBool("enabled", true);
    wifiPrefs.end();
    if (wifi_api_base.isEmpty()) wifi_api_base = default_api_base();
    wifi_has_creds = wifi_ssid.length() > 0;
}

static void save_wifi_config()
{
    wifiPrefs.begin("yuncun", false);
    wifiPrefs.putString("ssid", wifi_ssid);
    wifiPrefs.putString("pass", wifi_password);
    wifiPrefs.putString("api", wifi_api_base);
    wifiPrefs.putString("token", wifi_token);
    wifiPrefs.putBool("enabled", wifi_enabled);
    wifiPrefs.end();
}

static void update_link_icon()
{
    if (data_wifi_icon == NULL) return;
#if USE_SERIAL_LINK
    bool wifi_linked = wifi_mode && WiFi.status() == WL_CONNECTED;
    lv_label_set_text(data_wifi_icon, wifi_linked ? LV_SYMBOL_WIFI : LV_SYMBOL_USB);
#else
    lv_label_set_text(data_wifi_icon, LV_SYMBOL_WIFI);
#endif
}

static void set_online(bool online)
{
    bool wifi_linked = wifi_mode && WiFi.status() == WL_CONNECTED;
    uint32_t color = online ? (wifi_linked ? 0x2E9E5B : 0x2F6BD8) : 0x9FB0C7;
    lv_obj_set_style_text_color(data_wifi_icon, lv_color_hex(color), 0);
    update_link_icon();
}

static void reinit_display_after_power_dip()
{
    // A weak battery can reset the ST7735 during the WiFi association burst
    // while the ESP32 itself keeps running, leaving a white panel. Re-run the
    // panel init after the radio settles and force a full LVGL repaint.
    delay(250);
    tft.init();
    tft.setRotation(TFT_ROTATION);
    lv_obj_invalidate(lv_scr_act());
    lv_refr_now(NULL);
}

static void stop_wifi_and_forget()
{
    WiFi.disconnect(true);
    WiFi.mode(WIFI_OFF);
    lan_discovery.stop();
    lan_discovery_started = false;
    lan_discovery_reported = false;
    wifi_mode = false;
    wifi_enabled = false;
    // Keep SSID/password/API base/token in NVS so the switch can turn WiFi
    // back on later, but do not auto-connect on the next boot.
    save_wifi_config();
    set_online(false);
    Serial.println("WIFI_OFF");
}

static void start_lan_discovery()
{
    if (lan_discovery_started) return;
    if (lan_discovery.begin(8789)) {
        lan_discovery_started = true;
        Serial.print("LAN discovery listening on ");
        Serial.println(WiFi.localIP());
    }
}

static void poll_lan_discovery()
{
    if (!lan_discovery_started) return;
    int size = lan_discovery.parsePacket();
    if (size <= 0) return;
    char buf[96];
    int len = lan_discovery.read(buf, sizeof(buf) - 1);
    if (len <= 0) return;
    buf[len] = 0;
    if (strncmp(buf, "YUNCUN_HTTP ", 12) != 0) return;
    char ip[48];
    int port = 0;
    if (sscanf(buf + 12, "%47s %d", ip, &port) != 2 || port <= 0) return;
    String discovered = String("http://") + String(ip) + ":" + String(port);
    if (wifi_api_base.startsWith("https://")) return;
    if (discovered != wifi_api_base) {
        wifi_api_base = discovered;
        lan_discovery_reported = false;
    }
    if (!lan_discovery_reported) {
        Serial.print("LAN server: ");
        Serial.println(discovered);
        lan_discovery_reported = true;
    }
}

static void report_page(int page)
{
    if (wifi_mode && WiFi.status() == WL_CONNECTED) {
        String base = wifi_api_base.length() ? wifi_api_base : default_api_base();
        WiFiClient plain;
        WiFiClientSecure secure;
        HTTPClient http;
        http.setTimeout(2000);
        if (!http_begin(http, plain, secure, base + "/api/device-page")) return;
        http.addHeader("Content-Type", "application/json");
        http_add_token(http, base + "/api/device-page");
        String body = String("{\"page\":") + String(page) + "}";
        http.POST(body);
        http.end();
        return;
    }
    Serial.print("PAGE:");
    Serial.println(page);
}

static void update_ui(JsonObject root)
{
    String time = root["time"] | "--:--";
    String date = root["date"] | "";
    String weekday = root["weekday"] | "";
    int week = root["week"] | 0;
    int next_in_min = root["next_in_min"] | 0;
    int page = root["page"] | 0;
    long page_rev = root["page_rev"] | -1;

    set_text(data_time, time);
    set_text(amb_time, time);
    String dateShort = date;
    if (date.length() >= 10) {
        dateShort = date.substring(5, 7) + "/" + date.substring(8, 10);
    }
    set_text(data_date, weekday + " " + dateShort);
    set_text(data_week, String("第") + String(week) + "周");

    JsonArray schedule = root["schedule"].as<JsonArray>();
    int highlight_idx = -1;
    int count = 0;
    bool has_now = false;
    uint32_t row_colors[2] = {0xF2F4F8, 0xF2F4F8};
    for (JsonObject item : schedule) {
        if (count < 2) {
            String line = String(item["start"].as<String>()) + " " + String(item["name"].as<String>());
            String room = item["room"].as<String>();
            if (!room.isEmpty()) {
                line += " " + room;
            }
            set_text(data_schedule_row[count], line);
            String phase = item["phase"].as<String>();
            if (phase == "now") {
                row_colors[count] = 0xFF6B6B;
            } else if ((item["highlight"] | false) && next_in_min > 0 && next_in_min <= 30) {
                row_colors[count] = 0xFFD166;
            }
            if (item["highlight"] | false) {
                highlight_idx = count;
            }
        }
        if (String(item["phase"].as<String>()) == "now") {
            has_now = true;
        }
        count++;
    }
    for (int i = count; i < 2; i++) {
        set_text(data_schedule_row[i], "");
    }
    if (count == 0) {
        set_text(data_schedule_row[0], "今日无课");
        row_colors[0] = 0x9FB0C7;
    }

    // No green background highlight; color carries the urgency of the lesson.
    lv_obj_add_flag(data_schedule_hl, LV_OBJ_FLAG_HIDDEN);
    for (int i = 0; i < 2; i++) {
        lv_obj_set_style_text_color(data_schedule_row[i], lv_color_hex(row_colors[i]), 0);
    }

    // The old green pill is intentionally gone; urgency is conveyed by color.
    String countdown;
    uint32_t countdown_color = 0x9FB0C7;
    if (has_now) {
        countdown = "正在上课";
        countdown_color = 0xFF6B6B;  // bright red for contrast on the dark header
    } else if (next_in_min > 0) {
        countdown = String("下节 ") + String(next_in_min) + "分";
        countdown_color = next_in_min <= 30 ? 0xFFD166 : 0xF2F4F8;
    } else {
        countdown = "今日无课";
        countdown_color = 0x9FB0C7;  // same secondary color as the weekday/date
    }
    set_text(data_countdown, countdown);
    lv_obj_set_style_text_color(data_countdown, lv_color_hex(countdown_color), 0);
    // The old green pill is intentionally gone; urgency is conveyed by color.
    lv_obj_add_flag(data_countdown_bg, LV_OBJ_FLAG_HIDDEN);

    JsonObject weather = root["weather"].as<JsonObject>();
    int weather_code = weather["code"] | -1;
    int temp = weather["temp"] | 0;
    int humidity = weather["humidity"] | 0;
    String weather_text = weather["text"] | "天气";
    set_text(data_weather_text, weather_text + " " + String(temp) + "°C");
    apply_weather_style(weather_code);
    (void)humidity;

    JsonObject lyrics = root["lyrics"].as<JsonObject>();
    String title = lyrics["title"] | "";
    String artist = lyrics["artist"] | "";
    String line = lyrics["line"] | "";
    String next1 = lyrics["next1"] | "";
    String next2 = lyrics["next2"] | "";
    float pos = lyrics["pos"] | 0.0F;
    float duration = lyrics["duration"] | 0.0F;

    if (title.isEmpty()) {
        title = "未检测到播放";
        artist = "";
        line = "打开网易云播放歌曲";
        next1 = "";
        next2 = "";
        pos = 0;
        duration = 0;
    }
    if (line.isEmpty()) line = "暂无歌词";
    if (duration > 0 && pos > duration) pos = duration;

    String song_line = title;
    if (!artist.isEmpty()) {
        song_line += " / " + artist;
    }
    set_text(data_song, song_line);
    set_text(data_lyric_cur, line);
    set_text(data_lyric_next1, next1);

    set_text(amb_song, title);
    set_text(amb_artist, artist);
    set_text(amb_lyric_cur, line);
    set_text(amb_lyric_next1, next1);
    set_text(amb_lyric_next2, next2);

    int pv = progress_value(pos, duration);
    lv_bar_set_value(data_progress, pv, LV_ANIM_OFF);
    lv_bar_set_value(amb_progress, pv, LV_ANIM_OFF);

    int cur = (int)(pos + 0.5F);
    int total = (int)(duration + 0.5F);
    if (cur < 0) cur = 0;
    if (total > 0 && cur > total) cur = total;
    char timebuf[32];
    if (total > 0) {
        snprintf(timebuf, sizeof(timebuf), "%d:%02d / %d:%02d",
                 cur / 60, cur % 60, total / 60, total % 60);
    } else {
        snprintf(timebuf, sizeof(timebuf), "%d:%02d / --:--", cur / 60, cur % 60);
    }
    set_text(amb_time_progress, timebuf);

    if (page_rev != last_page_rev) {
        last_page_rev = page_rev;
        if (page != current_page) {
            show_page(page);
        }
    }
}

static String serialLine;

static void apply_cover(int w, int h, int len)
{
    if (len == 0) {
        lv_obj_add_flag(amb_cover, LV_OBJ_FLAG_HIDDEN);
        return;
    }
    if (w != 80 || h != 64 || len != (int)sizeof(cover_in)) return;

    for (int y = 0; y < 64; y++) {
        for (int x = 0; x < 80; x++) {
            int src = (y * 80 + x) * 2;
            uint16_t c = (uint16_t)cover_in[src] | ((uint16_t)cover_in[src + 1] << 8);
            for (int dy = 0; dy < 2; dy++) {
                for (int dx = 0; dx < 2; dx++) {
                    int dst = ((y * 2 + dy) * 160 + (x * 2 + dx)) * 2;
                    cover_pixels[dst] = (uint8_t)(c & 0xFF);
                    cover_pixels[dst + 1] = (uint8_t)(c >> 8);
                }
            }
        }
    }
    lv_img_set_src(amb_cover, &amb_cover_dsc);
    lv_obj_invalidate(amb_cover);
    lv_obj_clear_flag(amb_cover, LV_OBJ_FLAG_HIDDEN);
    lv_obj_invalidate(lv_scr_act());
}

static void apply_wallpaper(int w, int h, int len)
{
    if (len == 0) {
        data_wallpaper_visible = false;
        lv_obj_add_flag(data_wallpaper, LV_OBJ_FLAG_HIDDEN);
        // Restore the weather atmosphere shapes.
        if (last_weather_code != -999) {
            int code = last_weather_code;
            last_weather_code = -999;
            apply_weather_style(code);
        }
        return;
    }
    if (w != 80 || h != 64 || len != (int)sizeof(cover_in)) return;

    for (int y = 0; y < 64; y++) {
        for (int x = 0; x < 80; x++) {
            int src = (y * 80 + x) * 2;
            uint16_t c = (uint16_t)cover_in[src] | ((uint16_t)cover_in[src + 1] << 8);
            for (int dy = 0; dy < 2; dy++) {
                for (int dx = 0; dx < 2; dx++) {
                    int dst = ((y * 2 + dy) * 160 + (x * 2 + dx)) * 2;
                    wallpaper_pixels[dst] = (uint8_t)(c & 0xFF);
                    wallpaper_pixels[dst + 1] = (uint8_t)(c >> 8);
                }
            }
        }
    }
    data_wallpaper_visible = true;
    lv_img_set_src(data_wallpaper, &data_wallpaper_dsc);
    lv_obj_clear_flag(data_wallpaper, LV_OBJ_FLAG_HIDDEN);
    lv_obj_invalidate(data_wallpaper);
    // A full-screen image occasionally leaves stale pixels in the last rows;
    // invalidate the whole active screen so LVGL repaints every row.
    lv_obj_invalidate(lv_scr_act());
    if (data_sun) lv_obj_add_flag(data_sun, LV_OBJ_FLAG_HIDDEN);
    for (int i = 0; i < 3; i++) {
        if (data_cloud[i]) lv_obj_add_flag(data_cloud[i], LV_OBJ_FLAG_HIDDEN);
    }
}

static void scan_wifi_networks()
{
    Serial.println("WIFI_SCAN_BEGIN");
    bool was_connected = WiFi.status() == WL_CONNECTED;
    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    delay(120);
    int n = WiFi.scanNetworks(false, true);
    if (n < 0) n = 0;
    for (int i = 0; i < n; i++) {
        String ssid = WiFi.SSID(i);
        if (ssid.length() == 0) continue;
        Serial.print("WIFI_NET ");
        Serial.print(WiFi.RSSI(i));
        Serial.print(" ");
        Serial.print((int)WiFi.encryptionType(i));
        Serial.print(" ");
        Serial.println(ssid);
    }
    WiFi.scanDelete();
    Serial.println("WIFI_SCAN_END");
    if (was_connected && wifi_has_creds) {
        if (connect_wifi_creds(wifi_ssid, wifi_password, 5000)) {
            Serial.print("WIFI_OK ");
            Serial.println(WiFi.localIP());
        }
    }
}

static void handle_wifi_command(JsonObject doc)
{
    String cmd = doc["cmd"] | "";
    if (cmd == "wifi_scan") {
        scan_wifi_networks();
        return;
    }
    if (cmd == "wifi_off") {
        stop_wifi_and_forget();
        return;
    }
    if (cmd == "wifi_on") {
        String token = doc["token"] | "";
        if (!token.isEmpty()) wifi_token = token;
        if (!wifi_has_creds || wifi_ssid.isEmpty()) {
            Serial.println("WIFI_FAIL no saved network");
            return;
        }
        Serial.print("WIFI_CONNECTING ");
        Serial.println(wifi_ssid);
        if (!connect_wifi_creds(wifi_ssid, wifi_password, 15000)) {
            wifi_enabled = false;
            save_wifi_config();
            Serial.println("WIFI_FAIL timeout");
            return;
        }
        wifi_enabled = true;
        wifi_mode = true;
        wifi_cover_key = "";
        wifi_cover_rev = -1;
        wifi_wallpaper_rev = -999;
        save_wifi_config();
        last_poll_ms = millis() - API_POLL_MS;
        last_wifi_ms = millis();
        update_link_icon();
        Serial.print("WIFI_OK ");
        Serial.println(WiFi.localIP());
        reinit_display_after_power_dip();
        return;
    }
    if (cmd != "wifi_connect") return;

    String ssid = doc["ssid"] | "";
    String password = doc["password"] | "";
    String api_base = doc["api_base"] | "";
    String token = doc["token"] | "";
    if (api_base.isEmpty()) api_base = default_api_base();
    while (api_base.endsWith("/")) api_base.remove(api_base.length() - 1);
    if (ssid.isEmpty()) {
        Serial.println("WIFI_FAIL missing ssid");
        return;
    }

    Serial.print("WIFI_CONNECTING ");
    Serial.println(ssid);
    if (!connect_wifi_creds(ssid, password, 15000)) {
        Serial.println("WIFI_FAIL timeout");
        return;
    }

    wifi_ssid = ssid;
    wifi_password = password;
    wifi_api_base = api_base;
    wifi_token = token;
    wifi_has_creds = true;
    wifi_enabled = true;
    wifi_mode = true;
    wifi_cover_key = "";
    wifi_cover_rev = -1;
    wifi_wallpaper_rev = -999;
    save_wifi_config();
    last_poll_ms = millis() - API_POLL_MS;
    last_wifi_ms = millis();
    update_link_icon();
    Serial.print("WIFI_OK ");
    Serial.println(WiFi.localIP());
    reinit_display_after_power_dip();
}

static void process_state_line(const String &payload)
{
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, payload);
    if (err) {
        Serial.print("serial JSON error: ");
        Serial.println(err.c_str());
        set_online(false);
        return;
    }
    JsonObject root = doc.as<JsonObject>();
    if (root["cmd"].is<const char *>()) {
        handle_wifi_command(root);
        return;
    }
    // Keep accepting USB state even while WiFi is linked. This gives a safe
    // fallback when the PC and board are temporarily on different networks;
    // unplugging USB still leaves the HTTP polling path active.
    bool server_wifi_enabled = root["wifi_enabled"] | true;
    if (!server_wifi_enabled && wifi_mode) {
        stop_wifi_and_forget();
        return;
    }
    String remote_base = root["remote_base"] | "";
    if (remote_base.startsWith("https://") && remote_base != wifi_api_base) {
        wifi_api_base = remote_base;
        save_wifi_config();
        Serial.print("REMOTE_BASE ");
        Serial.println(remote_base);
    }
    update_ui(root);
    set_online(true);
}

static unsigned int image_checksum(const uint8_t *buf, size_t len)
{
    unsigned int sum = 0;
    for (size_t i = 0; i < len; i++) sum = (sum + buf[i]) & 0xFFFF;
    return sum;
}

static void process_serial_input(void)
{
    while (Serial.available()) {
        char c = (char)Serial.read();
        if (c == '\n') {
            if (serialLine.startsWith("WALLPAPER ")) {
                int w = 0, h = 0, len = 0;
                unsigned int expected = 0;
                int matched = sscanf(serialLine.c_str(), "WALLPAPER %d %d %d %u", &w, &h, &len, &expected);
                if (matched >= 3) {
                    if (len == 0) {
                        apply_wallpaper(0, 0, 0);
                    } else if (w == 80 && h == 64 && len == (int)sizeof(cover_in)) {
                        size_t got = 0;
                        unsigned long start = millis();
                        while (got < (size_t)len && millis() - start < 6000) {
                            while (Serial.available() && got < (size_t)len) {
                                cover_in[got++] = (uint8_t)Serial.read();
                            }
                            if (got < (size_t)len) delay(1);
                        }
                        bool ok = got == (size_t)len;
                        if (ok && matched == 4) ok = image_checksum(cover_in, got) == expected;
                        if (ok) {
                            apply_wallpaper(w, h, len);
                            Serial.println("WALLPAPER_OK");
                        } else {
                            Serial.println("WALLPAPER_RETRY");
                        }
                    }
                }
                serialLine = "";
                return;
            }
            if (serialLine.startsWith("COVER ")) {
                int w = 0, h = 0, len = 0;
                unsigned int expected = 0;
                int matched = sscanf(serialLine.c_str(), "COVER %d %d %d %u", &w, &h, &len, &expected);
                if (matched >= 3) {
                    if (len == 0) {
                        apply_cover(0, 0, 0);
                    } else if (w == 80 && h == 64 && len == (int)sizeof(cover_in)) {
                        size_t got = 0;
                        unsigned long start = millis();
                        while (got < (size_t)len && millis() - start < 6000) {
                            while (Serial.available() && got < (size_t)len) {
                                cover_in[got++] = (uint8_t)Serial.read();
                            }
                            if (got < (size_t)len) delay(1);
                        }
                        bool ok = got == (size_t)len;
                        if (ok && matched == 4) ok = image_checksum(cover_in, got) == expected;
                        if (ok) {
                            apply_cover(w, h, len);
                            Serial.println("COVER_OK");
                        } else {
                            Serial.println("COVER_RETRY");
                        }
                    }
                }
                serialLine = "";
                return;
            }
            if (!serialLine.isEmpty() && serialLine[0] == '{') {
                process_state_line(serialLine);
            }
            serialLine = "";
        } else if (c != '\r') {
            if (serialLine.length() < 4096) {
                serialLine += c;
            } else {
                serialLine = "";
            }
        }
    }
}

static bool http_get_binary(const String &url, uint8_t *buf, size_t len)
{
    WiFiClient plain;
    WiFiClientSecure secure;
    HTTPClient http;
    http.setTimeout(5000);
    if (!http_begin(http, plain, secure, url)) return false;
    http_add_token(http, url);
    int code = http.GET();
    if (code != HTTP_CODE_OK) {
        http.end();
        return false;
    }
    WiFiClient *stream = http.getStreamPtr();
    if (!stream) {
        http.end();
        return false;
    }
    stream->setTimeout(1200);
    size_t got = 0;
    unsigned long start = millis();
    while (got < len && millis() - start < 5000) {
        size_t n = stream->readBytes(buf + got, (size_t)min((int)(len - got), 1024));
        if (n == 0) {
            if (!stream->connected()) break;
            delay(5);
            continue;
        }
        got += n;
    }
    http.end();
    return got == len;
}

static void fetch_remote_images(JsonObject root)
{
    String base = wifi_api_base.length() ? wifi_api_base : default_api_base();
    String key = root["lyrics"]["cover_key"] | "";
    int cover_rev = root["cover_rev"] | 0;
    if (key != wifi_cover_key || cover_rev != wifi_cover_rev) {
        if (key.length() == 0) {
            apply_cover(0, 0, 0);
            wifi_cover_key = "";
            wifi_cover_rev = cover_rev;
        } else if (http_get_binary(base + "/api/cover.raw?key=" + key, cover_in, sizeof(cover_in))) {
            apply_cover(80, 64, (int)sizeof(cover_in));
            wifi_cover_key = key;
            wifi_cover_rev = cover_rev;
        }
    }

    int rev = root["wallpaper_rev"] | 0;
    if (rev != wifi_wallpaper_rev) {
        if (rev > 0 && http_get_binary(base + "/api/wallpaper.raw", cover_in, sizeof(cover_in))) {
            apply_wallpaper(80, 64, (int)sizeof(cover_in));
        } else {
            apply_wallpaper(0, 0, 0);
        }
        wifi_wallpaper_rev = rev;
    }
}

static void poll_server(void)
{
    if (WiFi.status() != WL_CONNECTED) {
        connect_wifi(3000);
        if (WiFi.status() != WL_CONNECTED) {
            set_online(false);
            return;
        }
    }

    WiFiClient plain;
    WiFiClientSecure secure;
    HTTPClient http;
    http.setTimeout(4000);
    String base = wifi_api_base.length() ? wifi_api_base : default_api_base();
    if (!http_begin(http, plain, secure, base + "/api/state")) {
        set_online(false);
        return;
    }
    http_add_token(http, base + "/api/state");
    int code = http.GET();
    if (code != HTTP_CODE_OK) {
        http.end();
        set_online(false);
        return;
    }

    String payload = http.getString();
    http.end();

    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, payload);
    if (err) {
        Serial.print("JSON error: ");
        Serial.println(err.c_str());
        set_online(false);
        return;
    }

    JsonObject root = doc.as<JsonObject>();
    bool server_wifi_enabled = root["wifi_enabled"] | true;
    if (!server_wifi_enabled && wifi_mode) {
        stop_wifi_and_forget();
        return;
    }
    String remote_base = root["remote_base"] | "";
    if (remote_base.startsWith("https://") && remote_base != wifi_api_base) {
        wifi_api_base = remote_base;
        save_wifi_config();
        Serial.print("REMOTE_BASE ");
        Serial.println(remote_base);
    }
    update_ui(root);
    set_online(true);
    fetch_remote_images(root);
}

void setup()
{
    Serial.setRxBufferSize(32768);
    Serial.begin(SERIAL_BAUD);
    delay(300);

#if PAGE_BUTTON_PIN >= 0
    pinMode(PAGE_BUTTON_PIN, INPUT_PULLUP);
#endif

#ifdef TFT_BL
    pinMode(TFT_BL, OUTPUT);
    digitalWrite(TFT_BL, HIGH);
#endif

    tft.init();
    tft.setRotation(TFT_ROTATION);
    tft.fillScreen(TFT_BLACK);

    lv_init();
    lv_disp_draw_buf_init(&draw_buf, disp_buf, NULL, 160 * 20);

    lv_disp_drv_init(&disp_drv);
    disp_drv.hor_res = 160;
    disp_drv.ver_res = 128;
    disp_drv.flush_cb = flush_cb;
    disp_drv.draw_buf = &draw_buf;
    lv_disp_drv_register(&disp_drv);

    create_ui();
    lv_timer_handler();

    Serial.println("Yuncun Station starting (USB serial)...");
    serialLine.reserve(2048);
    load_wifi_config();
    if (wifi_has_creds && wifi_enabled) {
        delay(500);  // let the panel/battery rail settle before the radio burst
        if (connect_wifi_creds(wifi_ssid, wifi_password, 8000)) {
            wifi_mode = true;
            Serial.print("WIFI_OK ");
            Serial.println(WiFi.localIP());
            reinit_display_after_power_dip();
        } else {
            Serial.println("WIFI_FAIL timeout");
        }
    }
    update_link_icon();
    last_poll_ms = millis() - API_POLL_MS;
    last_wifi_ms = millis();
}

void loop()
{
    lv_timer_handler();
    unsigned long now = millis();

#if PAGE_BUTTON_PIN >= 0
    bool down = (digitalRead(PAGE_BUTTON_PIN) == LOW);
    if (down && !button_was_down && now - last_button_ms > 200) {
        last_button_ms = now;
        int next_page = current_page == 0 ? 1 : 0;
        show_page(next_page);
        report_page(next_page);
    }
    button_was_down = down;
#endif

    process_serial_input();
    if (wifi_mode && WiFi.status() == WL_CONNECTED) {
        poll_lan_discovery();
    }

    if (wifi_mode) {
        if (WiFi.status() != WL_CONNECTED && now - last_wifi_ms > 5000) {
            last_wifi_ms = now;
            if (wifi_has_creds) {
                connect_wifi_creds(wifi_ssid, wifi_password, 3000);
                update_link_icon();
            }
        }
        if (WiFi.status() == WL_CONNECTED && now - last_poll_ms >= API_POLL_MS) {
            last_poll_ms = now;
            poll_server();
        }
    }

    delay(5);
}

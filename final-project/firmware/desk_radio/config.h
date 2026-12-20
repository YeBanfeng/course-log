#pragma once

// ======== 网络配置 ========
// ESP32-S3 只支持 2.4GHz WiFi；实际 WiFi 凭据通过控制台的“连接 WiFi”下发并保存到 NVS。
// 这里的常量只是首次编译/没有 NVS 凭据时的默认值，发布时保持占位符。
#define WIFI_SSID "YOUR_WIFI_SSID"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"

// PC 上运行 server/server.py 后，把 IP 换成电脑的局域网 IP。
// 默认端口 8787；Windows 上可用 ipconfig 查看。
#define API_URL "http://192.168.1.100:8787/api/state"

// 传输方式：
//   0 = WiFi，ESP32 直接请求电脑的 /api/state
//   1 = USB 串口，电脑运行 serial_bridge.py 把 /api/state 推给开发板
// 当前固件使用 USB 串口做配置/备用通道，WiFi 模式可在运行时开启。
#define USE_SERIAL_LINK 1

// 轮询间隔（毫秒）。歌词换行需要比较及时，建议 1 秒左右。
#define API_POLL_MS 1000

// USB 串口桥的波特率，与 serial_bridge.py 保持一致。
#define SERIAL_BAUD 115200

// 1.8 寸 ST7735S 原生 128x160 竖屏；现在按横屏 160x128 使用。
// 3 = 相对横屏旋转 180°。
#define TFT_ROTATION 3

// 用板载 BOOT 键切页：GPIO0 运行时按下为低电平。不想用就改成 -1。
#define PAGE_BUTTON_PIN 0

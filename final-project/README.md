# 云村小站

> 下节课在哪 · 今天什么天气 · 正在听什么歌

一个放在桌面的校园小终端：ESP32-S3 驱动 1.8 寸 TFT，屏幕本地渲染
**今日课程 / 当前天气 / 网易云当前歌词**。电脑端 Python 服务负责采集数据，
并提供带实时投影的控制窗口，用于切页、上传壁纸和录入课程表。

显示硬件：**1.8 英寸、128×160、ST7735S、SPI**，软件按 **160×128 横屏**使用。

本工程参考了 [rlcd-ai-lab-dashboard](https://github.com/Cycsics/rlcd-ai-lab-dashboard)
的“电脑端服务 + ESP32 显示端”架构，显示部分改为适配 ST7735S，并把数据换成了
课表、天气和歌词。

## 成果展示（2026-12-20）

<p><img src="images/final-demo-01-overview.jpg" width="100%" alt="电脑端控制台与桌面终端联调"></p>
<p><sub>整机联调：电脑端控制台实时投影，桌面终端同步显示歌词氛围页</sub></p>

<table>
<tr>
<td width="50%"><img src="images/final-demo-02-data.jpg" width="100%" alt="主页面实机"><br><sub>主页面实机：课程、天气与当前歌词</sub></td>
<td width="50%"><img src="images/final-demo-03-ambiance.jpg" width="100%" alt="氛围页实机"><br><sub>氛围页实机：专辑封面背景与歌词</sub></td>
</tr>
</table>

## 当前显示

### 数据页（深色）

- 时间、日期、星期；
- 教学周 + 下节/正在上课状态；半小时以上白色、半小时内黄色、正在上课红色、无课灰色，不再使用绿色胶囊底；
- 天气文字、天气图标、WiFi/USB 连接图标；
- 最多 2 条课程，显示“时间 + 课程名 + 教室”；
  - 保留当前课和已结束 10 分钟内的课；
  - 课程文字按状态着色：当前课红色，半小时内下一节黄色，半小时以上白色，无课灰色；不再使用绿色底色高亮；
- 歌名/歌手合并为一行，字号与左侧日程相同，右对齐；
- 当前歌词 + 下一句歌词（只显示两行）；单行文字超出宽度时自动循环滚动；
- 全宽、细进度条（不显示播放时间）；
- 主页面带天气氛围背景：晴/多云/雨/雪/雷按天气代码切换暗色渐变，
  并叠加低透明度太阳、云层；天气图标使用透明背景，顶部分隔条已移除；
- 可在电脑端上传自定义壁纸；壁纸会裁成 80×64、压暗虚化后**全屏**铺在数据页，
  清除壁纸后自动恢复天气背景；主页壁纸的亮度和虚化可在控制台滑杆或 `/api/appearance` 调整；
- 深色背景，所有正文使用 12px 中文字体，歌词当前句 14px。

### 歌词氛围页

- 当前歌曲的**专辑封面作为背景**，亮度和虚化可在控制台或 `/api/appearance` 调整；
- 封面不可用时回退到深色渐变 + 云层/光晕；
- 当前歌词大号显示，后两句缩小显示；单行超出宽度时循环滚动；
- 歌名、歌手、时间；
- 全宽细进度条（比之前上移，给底部留时间）；
- 右下角用小字号显示当前播放时间 / 总时长；
- 背景会按天气代码切换色调，并显示/隐藏太阳和云层。

### 切页方式

- 板载 BOOT 键（GPIO0）本地切换；
- 电脑端独立控制窗口（桌面快捷方式“云村小站”）点击按钮远程切换；
- 固件会把 BOOT 切换后的实际页面通过 `/api/device-page`（WiFi 模式）或串口桥上报给电脑。

## 电脑端软件与投影

桌面已放置快捷方式 **云村小站**。双击后运行 `pc_app.py`：

- 如果本地服务未运行，会在后台启动 `server.py`；
- 如果串口桥未运行，会在后台启动 `serial_bridge.py`；
- 以独立应用窗口打开控制台（Edge `--app` 模式，没有地址栏和标签栏）；
- 窗口左侧是 **电脑端投影**：按当前显示数据实时渲染，并跟随设备当前页；
- 可以在窗口里切换页面、上传/清除壁纸、调整壁纸亮度/虚化、扫描并连接 2.4GHz WiFi、上传并识别课程表。

投影是按当前数据渲染的电脑端预览，不是从 TFT 回读的照片；页面布局与固件保持一致，超宽单行文字也会循环滚动。
如果只想启动后台服务而不打开窗口：

```powershell
python pc_app.py --no-open
```

也可以继续使用浏览器打开：

```text
http://<电脑局域网IP>:8787/
```

控制台现在只保留必要入口：

- 查看电脑端投影；
- 点击“数据页 / 歌词氛围页”远程切换页面；
- 上传主页面壁纸（任意常见图片格式），或清除壁纸恢复天气背景；
- 上传/粘贴课程表文本，自动识别后保存为每周课表；
- 原来的“配置显示内容”和歌曲手动覆盖表单已从软件中移除；
- 自动数据仍来自网易云、Open-Meteo 和 `server/schedule.json`。

### 课程表上传

窗口右侧“课程表识别与录入”支持：

- 上传 `.txt` / `.csv` / `.tsv` / `.md` / `.json` 文件；
- 直接粘贴文本后点击“自动识别”；
- 每行一门课：`周一 08:00-09:40 高等数学 A101`；
- 节次格式：`星期一 第1-2节 大学英语 B203`；
- CSV/制表符/表格列：`周一,08:00,09:40,高等数学,A101`；
- 识别结果会显示成可编辑 JSON，确认后“保存为每周课表”；
- 保存时会自动关闭“手动覆盖今日日程”，让板子使用新课程表。

## 进度与封面

### 真实播放进度

网易云 3.x 在 Windows 上通常不提供 SMTC 播放时间轴，所以服务端读取：

```text
%LOCALAPPDATA%\NetEase\CloudMusic\cloudmusic.elog
```

`server/elog_watcher.py` 解码这个日志并维护位置锚点。它能识别：

- 新歌开始 / `native播放state`；
- `setPlayingPosition`（拖动进度条）；
- 播放结束和退出。

因此拖动进度条后，板子上的进度线和歌词会在下一次轮询时跟上，**不需要重启网易云**。
如果日志不可用或版本变化，会自动退回“识别到歌曲后计时”的兜底方式。

### 英文歌歌词兜底

有些歌曲在网易云没有 LRC（例如本次测试的 `Stardust - Dan Bravo / J.O.Y`），
但歌名、歌手、封面都正常。服务会先按网易云歌词接口取，失败后再查询
[LRCLIB](https://lrclib.net/)：

- 有同步歌词（`syncedLyrics`）时按时间轴显示；
- 只有纯文本歌词（`plainLyrics`）时，按歌曲时长把行均匀分配到近似时间轴，
  保证能显示并随播放前进，但时间不是逐句精确到毫秒；
- 两者都取不到时才显示“暂无歌词”；
- 也可手工把 `.lrc` 放进 `server/lyrics/` 覆盖。

### 专辑封面背景

`server.py` 通过网易云歌曲详情取得当前歌曲封面，转换成一张 80×64 的
暗化/虚化 RGB565 图片。串口桥在歌曲变化时把 10,240 字节封面帧发送给开发板，
固件放大到 160×128 并显示在氛围页。封面缓存按歌曲 ID 保存，切换页面不需要重传。

## 天气从哪里来

板子本身**不直接访问天气 API**：

1. 电脑端 `server.py` 请求 Open-Meteo（默认使用 `server/config.json` 中的成都经纬度），每 15 分钟刷新一次；
2. 服务把结果放进 `/api/state` 的 `weather` 字段；
3. ESP32 WiFi 模式直接 GET `/api/state`；当前 USB 模式由 `serial_bridge.py` 把同一份 JSON 推给板子；
4. 固件根据 `weather.code` 选择晴/少云/多云/雨/雪/雷图标。

天气缓存时间在 `config.json` 的 `weather_refresh_sec`；位置改 `latitude` / `longitude`。
天气是 Open-Meteo 的当前天气实况数据（不是本地传感器、也不是编造值）；软件界面已不再提供手动覆盖入口，接口里的覆盖字段保留作调试用途。

## 目录结构

```text
desk_radio/
├─ server/
│  ├─ server.py             数据 + 控制接口 + Web 控制台
│  ├─ elog_watcher.py       解码 cloudmusic.elog，获取真实进度
│  ├─ preview_renderer.py   电脑端投影/预览渲染
│  ├─ schedule_parser.py    课程表文本解析
│  ├─ control_page.html     电脑端控制页面
│  ├─ serial_bridge.py      把 /api/state、封面和壁纸帧推给 ESP32
│  ├─ config.json           端口、经纬度、教学周等
│  ├─ control.json          页面、覆盖配置
│  ├─ schedule.json         课表示例
│  ├─ requirements.txt
│  ├─ start_server.bat
│  ├─ start_bridge.bat      USB 串口桥（默认 COM12）
│  ├─ wallpaper.raw         上传后的数据页壁纸（运行后生成）
│  └─ lyrics/               可选本地 LRC 歌词
├─ firmware/
│  ├─ desk_radio/           Arduino sketch
│  │  ├─ desk_radio.ino     双页 UI、WiFi、串口、封面、JSON
│  │  ├─ config.h           WiFi / API_URL / 传输方式 / BOOT 切页
│  │  ├─ lv_conf.h
│  │  ├─ build_opt.h        ST7735S 驱动、引脚、SPI 配置
│  │  ├─ cjk10.c            10px 中文字体（下一句歌词等）
│  │  ├─ cjk12.c            12px 中文字体（主页面正文）
│  │  ├─ cjk14.c            14px 中文字体（当前歌词/氛围页标题）
│  │  ├─ cjk16.c            16px 中文字体（氛围页大歌词）
│  │  └─ weather_icons.c    6 个天气图标（20×14 RGB565+透明通道）
│  └─ screen_test/          单独的纯色屏幕诊断程序
├─ pc_app.py                电脑端独立窗口入口（桌面快捷方式调用）
├─ design/desk_radio.ico    桌面快捷方式图标
└─ README.md
```

## 硬件与接线

- ESP32-S3 Dev Module（当前按 16MB Flash + OPI PSRAM 配置）
- 1.8 寸 ST7735S TFT（128×160，SPI，3.3V）
- USB-C 数据线、杜邦线

| TFT 引脚 | ESP32-S3 | 说明 |
|---|---|---|
| GND | GND | 共地 |
| VCC | 3V3 | 按模块标注使用 3.3V |
| SCL/SCK | GPIO12 | SPI 时钟 |
| SDA/MOSI | GPIO11 | SPI 数据 |
| RES/RST | GPIO8 | 复位（当前代码已按 GPIO8 配置） |
| DC | GPIO9 | 数据/命令 |
| CS | GPIO10 | 片选 |
| BL/BLK | 3V3 | 背光（当前直接接 3V3） |

- 屏幕模块只接 3.3V，ESP32-S3 IO 不耐 5V。
- 屏幕按横屏使用，`config.h` 中 `TFT_ROTATION=1`；如果画面上下颠倒改成 3。
- 当前 `build_opt.h`：`ST7735_GREENTAB2`、SPI 8MHz、`TFT_RST=8`。
- `GREENTAB2` 用于消除该屏幕左右/底部边缘的随机彩色像素条。
- 如果画面偏移，可试 `ST7735_REDTAB` / `ST7735_BLACKTAB`；反相加 `-DTFT_INVERSION_ON`；红蓝互换加 `-DTFT_RGB_ORDER=TFT_BGR`。

## 电脑端服务

Windows / Python 3.9+：

```powershell
cd D:\DSH-Work\desk_radio\server
python -m pip install -r requirements.txt
python server.py
```

启动后控制台会打印控制台地址；当前使用的 IP 是 `10.106.139.236`：

```text
API: http://<电脑IP>:8787/api/state
控制台: http://<电脑IP>:8787/
```

- 把该 IP 填进 `firmware/desk_radio/config.h` 的 `API_URL`。
- ESP32 和电脑需要同一局域网；校园网开启 AP 隔离时用手机热点/随身路由器。
- Windows 防火墙首次询问时允许 Python 访问网络。
- 天气使用 Open-Meteo，无需 API Key；经纬度在 `server/config.json` 配置。
- 歌词自动读取网易云；本地 LRC 可放到 `server/lyrics/`。
- 封面临时处理依赖 Pillow；真实进度依赖网易云本机日志 `cloudmusic.elog`。

### USB + WiFi 双模式（当前固件）

固件开机先用 USB 串口作为配置和备用数据通道；在控制台“连接 WiFi”里扫描并选择 2.4GHz 网络后，板子会把凭据保存到 NVS 并直接 HTTP 轮询 `/api/state`、封面和壁纸。
**推荐方案：局域网自动发现。** 电脑接宽带（有线或 5GHz 都行），板子连接同一个路由器/宽带的 2.4GHz WiFi；电脑端 8787 只对本机控制台开放，板子通过自动发现找到电脑，不经过公网。跨网络时才使用下面的 HTTPS 隧道网关。

电脑端另开一个窗口：

```powershell
cd D:\DSH-Work\desk_radio\server
python serial_bridge.py --port COM12
```

或者双击 `start_bridge.bat`。

固件 `config.h` 设置：

```c
#define USE_SERIAL_LINK 1
#define SERIAL_BAUD 115200
```

串口桥会推送 `/api/state` JSON；歌曲变化或外观 revision 变化时还会发送 `COVER 80 64 10240`
头和 10,240 字节封面数据。开发板按 BOOT 切页时会回传 `PAGE:n`，桥接脚本再调用
`/api/device-page`。

WiFi 连接入口在控制台左侧“连接 WiFi”：点“扫描 2.4GHz WiFi”，选择网络、输入密码、点“连接 WiFi”。
状态会依次显示“正在扫描”“正在连接”“WiFi 连接成功，IP：…”。配置经 USB 串口下发给板子，成功后保存到 NVS；掉电重启会自动重连。
`SWJTU-WiFi` 实测可连接并获取 IP；同一路由器下，板子开机自动连 WiFi 后会自动发现电脑。
WiFi 模式拉取状态和图片失败时，串口桥仍然作为 USB 备用通道继续控制屏幕。

- 控制台提供“断开 WiFi / 切回 USB”和“开启 WiFi（已保存网络）”：断开后关闭自动连接、保留 NVS 凭据，重启保持 USB；点“开启 WiFi”会用保存的网络重连。
- 电池供电时 WiFi 发射瞬间可能让 ST7735 掉初始化而白屏。固件将 WiFi 发射功率降到 8.5dBm、启用 modem sleep、启动后延迟 500ms，并在 WiFi 连上后重新初始化 ST7735 并整屏重绘；若仍白屏，应检查电池/5V 供电的瞬态电流。
- 串口桥的本地 HTTP 请求已绕过 Windows 系统代理；断线后自动重连，并在重连/设备重启时强制重发状态、封面和壁纸。
- 板子开机后自动连接 NVS 中的 WiFi，并在 UDP 8789 监听电脑广播；电脑 IP 变化也不需要重新填写。控制台“Windows 登录后自动启动后台服务”会在系统登录后以后台方式启动 server/gateway/bridge。
- 安全：局域网内的 `/api/*` 也要求板子携带 per-install token；控制台仍只在本机 127.0.0.1 使用。公网广播只包含 IP/端口，不包含 token；tunnel 仍必须走 8788 的 token 网关。

### 跨网络访问（ngrok 固定域名）

`pc_app.py` 会启动 `remote_gateway.py`（本机 8788），只转发板子需要的 `/api/state`、封面、壁纸和页面上报，并要求 `X-Device-Token`；控制台和 `/api/control` 仍留在本机 8787。

前期的 ngrok 命令和手工复制地址已经集成到控制台：

1. 一次性：安装 ngrok，在 ngrok 控制台保留一个免费固定域名，复制 Authtoken。
2. 打开“跨网络访问（ngrok 固定域名）”，粘贴 Authtoken 和固定域名，勾选“启用跨网络访问”，点“保存并启动”。
3. 之后不用再管：电脑登录后 server 会自动启动 ngrok；板子会通过状态同步自动切换到固定公网地址。

Authtoken 只用于执行 ngrok 的配置命令，不保存在本项目配置里。固定域名必须是 `https://`；不要用临时 Quick Tunnel，因为电脑重启后 URL 会变化。需要使用 Cloudflare 等其他隧道时，可在 WiFi 卡片的“高级：其他 HTTPS 隧道地址”里手动填写指向 8788 的固定 HTTPS 地址。

### 接口

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/state` | 固件轮询的当前显示数据 |
| GET | `/api/control` | 读取页面和覆盖配置 |
| POST | `/api/control` | 修改教学周、天气/歌词/日程覆盖 |
| POST | `/api/page` | 远程切换页面，`{"page":0}` 数据页，`{"page":1}` 氛围页 |
| POST | `/api/device-page` | 固件 BOOT 切页后上报实际页面 |
| GET | `/api/cover.raw?key=<songId>` | 当前歌曲的 80×64 暗化封面 RGB565 |
| GET | `/api/preview.png?page=0/1` | 电脑端投影图片（PNG） |
| POST | `/api/wallpaper` | 上传主页面壁纸（multipart `file`） |
| DELETE | `/api/wallpaper` | 清除壁纸，恢复天气背景 |
| GET | `/api/wallpaper.raw` | 当前壁纸的 80×64 RGB565 数据 |
| GET/POST | `/api/appearance` | 读取/调整主页和氛围页亮度、虚化；POST 示例见下 |
| GET | `/api/wifi/status` | 扫描结果、连接状态、IP |
| POST | `/api/wifi/scan` | 让板子扫描 2.4GHz WiFi |
| POST | `/api/wifi/connect` | 让板子连接 `{ssid,password}` |
| POST | `/api/wifi/off` | 断开 WiFi，关闭自动连接并回到 USB 通道（保留凭据） |
| POST | `/api/wifi/on` | 用保存的 WiFi 凭据重新开启无线连接 |
| GET | `/api/device-command` | 串口桥读取待下发的设备命令 |
| GET/POST | `/api/autostart` | 查询/设置 Windows 登录后自动启动后台服务 |
| GET/POST | `/api/tunnel` | ngrok 固定域名隧道状态、域名、authtoken 配置和启停 |
| POST | `/api/wifi/event` | 串口桥回传扫描/连接事件 |
| GET | `/api/schedule` | 当前每周课程表 |
| POST | `/api/schedule` | 保存每周课程表 JSON |
| POST | `/api/schedule/parse` | 从文本识别课程表 |
| GET | `/api/health` | 服务、媒体会话、elog 进度、缓存状态 |
| GET | `/` | 电脑端 Web 控制台 |

亮度/虚化接口示例：

```json
POST /api/appearance
{
  "main": {"brightness": 0.80, "blur": 1.2},
  "ambiance": {"brightness": 0.70, "blur": 1.6}
}
```

亮度范围 0.05–1.5，虚化范围 0–6；`main` 是数据页上传壁纸，`ambiance` 是歌词页专辑封面。

`/api/state` 关键字段：

```json
{
  "page": 0,
  "page_rev": 0,
  "week": 16,
  "next_in_min": 62,
  "weather": {"temp": 18, "text": "多云", "humidity": 60, "code": 2},
  "schedule": [
    {"start": "14:00", "end": "15:40", "name": "计算机网络", "room": "A101", "highlight": true}
  ],
  "lyrics": {
    "title": "晴天", "artist": "周杰伦",
    "line": "当前歌词", "next1": "下一句", "next2": "再下一句",
    "pos": 20.0, "duration": 272.0,
    "position_source": "elog", "cover_key": "2668397359"
  }
}
```

`page_rev` 每次远程切页都会增加；固件只在 revision 变化时应用页面，因此
BOOT 本地切页不会被服务器旧的 page 值立即覆盖。

## 固件配置与编译

1. 修改 `firmware/desk_radio/config.h`：
   - 当前固件：`USE_SERIAL_LINK=1`，USB 串口用于 WiFi 配置和备用通道；
   - WiFi 名称/密码在控制台通过 USB 下发，不需要改 `config.h`；`API_URL` 仍可作为首次默认地址。
2. 在 Arduino IDE 中打开 `desk_radio.ino`，选择：
   - ESP32S3 Dev Module；
   - Flash Size 16MB；
   - Flash Mode DIO 80MHz；
   - Partition Scheme Custom（使用工程内 `partitions.csv`，4MB APP）；
   - PSRAM OPI PSRAM；
   - Upload Mode UART0 / Hardware CDC。
3. `build_opt.h` 会被 Arduino IDE 自动读取，不需要手动改 TFT_eSPI 的 `User_Setup.h`。
   其中 `-DUSE_FSPI_PORT` 用于解决 TFT_eSPI 在 ESP32-S3 + arduino-esp32 3.x 下
   把 SPI 寄存器基址当成 0、导致 `StoreProhibited` 崩溃的问题。

Arduino CLI：

```powershell
cd D:\DSH-Work\desk_radio
$cli = 'D:\Arduino\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe'
& $cli compile --fqbn "esp32:esp32:esp32s3:FlashMode=dio,FlashSize=16M,PartitionScheme=custom,PSRAM=opi" .\firmware\desk_radio
& $cli upload -p COM12 --fqbn "esp32:esp32:esp32s3:FlashMode=dio,FlashSize=16M,PartitionScheme=custom,PSRAM=opi" .\firmware\desk_radio
```

依赖库：TFT_eSPI 2.5.43、LVGL 8.3.11、ArduinoJson 7.4.3、arduino-esp32 3.3.12。

最近一次编译（含 WiFi、TLS、封面、壁纸、日程着色）：

```text
Sketch uses 3532399 bytes of the custom 4MB APP partition.
Global variables use 213612 bytes (65%) of dynamic memory, leaving 114068 bytes.
```

封面和壁纸各占约 40KB 放大缓冲，合计约 80KB；桌面投影端不占用 ESP32 资源。
固件串口 RX 缓冲区扩大到 32KB，串口桥按 2KB 分块发送图片；壁纸/封面帧带校验和，校验失败后自动重发，避免全屏图片传输时掉字节和底部彩点。

## 已知限制

- `ZJU-WiFi` 是 5GHz，ESP32-S3 只能连接 2.4GHz；无线控制需要电脑和板子处于同一个 2.4GHz 网络。
  当前已实现 USB 配置 + WiFi 运行 + USB 备用回退，并实测 `SWJTU-WiFi` 连接成功。
- 已通过实物屏幕验证：数据页、歌词氛围页、封面背景、BOOT 切页、控制台远程切页、
  课程+教室显示、日程/倒计时按状态着色、拖动进度后的同步；WiFi 扫描和连接成功提示已实测。
- 已烧录并可通过电脑端投影查看：主页面天气背景、上传壁纸/恢复天气背景、
  氛围页进度条上移及右下角时间。壁纸上传、投影和桌面快捷方式已实测。
- 网易云真实进度依赖本机 `cloudmusic.elog`；若日志不存在、版本改变或客户端退出，
  会自动退回歌曲切换后的计时兜底。软件界面已移除歌词/进度手动覆盖表单，但后端接口仍保留。
- 网易云没有 LRC 的歌曲会尝试 LRCLIB；纯文本歌词只有近似时间轴，两者都没有时显示
  “暂无歌词”。可把精确 `.lrc` 放进 `server/lyrics/`。
- 日程最多显示 2 条；当前课红色、半小时内下一节黄色、半小时以上白色、无课灰色，不再使用绿色底。
- 课程名/教室或歌词等超宽单行会自动循环滚动；短文本保持原有对齐方式。
- 控制台是局域网无鉴权页面，只建议在本地演示网络使用。
- 课程表解析支持常见的逐行文本、CSV/制表符、Markdown 表格和按星期分列的课表网格；
  识别结果会先显示在可编辑 JSON 中，保存前可以校正。
- 电脑端投影是按当前状态渲染的预览，不是 TFT 屏幕回读；天气图标使用和板子相同的 20×14 透明图标，连接方式使用相同的 WiFi/USB 符号。

## 后续可做

- 给歌词氛围页增加雨滴、雪花等动态粒子；
- 增加电量/传感器等扩展数据；
- 如需更真实的投影，可再加 TFT 屏幕回读/截图通道（当前是状态渲染预览）。

# 中期创客项目：人脸跟随智能窗帘

## 1. 项目简介

让窗帘"看见"人。USB 摄像头实时采集画面，ESP32-S3 在本地完成人脸检测，根据人脸在画面中的左右位置生成窗帘目标位置（0–100%），再通过 PWM 驱动舵机移动到对应角度。电脑端通过串口接收摄像头画面和检测状态，实时显示查看器。

## 2. 硬件

| 部件 | 型号 / 说明 | 连接 |
|:---|:---|:---|
| 主控 | ESP32-S3 DevKit（8 MB OPI PSRAM，16 MB Flash） | — |
| 摄像头 | USB UVC，640×480 MJPEG @25 fps（VID 0x349C / PID 0x3307） | USB Host |
| 舵机 | SG90（50 Hz PWM，0.5–2.5 ms） | 信号线 S → GPIO4，VCC → 5V，GND 共地 |
| 串口 | CH340 USB 转串口 | COM13，921600 |

> 舵机目前从开发板取电，动作正常；后续带窗帘负载时建议改用独立 5 V 电源并共地。

## 3. 软件链路

```
UVC 640x480 MJPEG
  → esp_new_jpeg 解码（1/2 缩放，320x240 RGB888）
  → 方向自动校准（0/90/180/270）
  → esp-dl HumanFaceDetectMSR01 人脸检测
  → 最高分人脸框 → 归一化中心 cx
  → target = EMA(cx * 100)，丢脸时保持上一次目标
  → LEDC PWM（GPIO4，50 Hz）驱动舵机 0–180°，2°/20 ms 平滑
  → UART 921600：JPEG 帧 + 状态包 → 电脑查看器
```

**检测参数：** 置信度阈值 0.15，NMS 0.5；忽略宽度 > 46%、高度 > 56% 或面积 > 16% 的"大框"（防止把人身体误检成脸）。

**串口状态包：**

```text
F,<seq>,<score>,<cx>,<cy>,<w>,<h>,<target>,<angle>,<rot>
N,<target>,<angle>
```

**电脑查看器：** `python tools/cam_viewer.py COM13`，窗口显示 640×480 画面、绿色人脸框、target 和舵机角度；按 `0`–`4` 可手动把 target 设为 0/25/50/75/100% 来测试舵机行程。

![查看器截图](../images/viewer_latest.png)

## 4. 目录结构

```
../firmware/              ESP-IDF 工程（不含第三方组件）
  CMakeLists.txt
  partitions.csv
  sdkconfig.defaults
  main/
    CMakeLists.txt
    face_track.cpp        主程序（含启动自检）
    test_face.h           启动自检用的参考人脸（320×240）
../tools/
  cam_viewer.py           电脑端串口查看器
../images/
  viewer_latest.png       查看器运行截图
```

## 5. 编译与运行

需要 ESP-IDF **v5.1.2**。第三方组件体积较大，没有直接放进仓库，需要按下面方式准备：

| 组件 | 版本 | 处理 |
|:---|:---|:---|
| `espressif/esp_new_jpeg` | 1.0.0 | 组件仓库直接拉取 |
| `espressif/usb_host_uvc` | 2.1.0 | 本地组件；把 `uvc_host.c` 和 `uvc_descriptor_parsing.c` 里的 `USB_EP_DESC_GET_MULT(ep_desc)` 替换为 `((uint8_t)((((ep_desc)->wMaxPacketSize) >> 11) & 0x03))`（IDF 5.1 没有这个宏） |
| `espressif/esp-dl` | 2.0.0 | 本地组件；`idf_component.yml` 的 `idf: 5.0.*` 改为 `>=5.0`；用 `idf_component_register` 重写 CMake，并链接 `libhuman_face_detect.a` + `libdl.a` |

将组件放到 `firmware/components/` 下之后：

```cmd
cd firmware
idf.py set-target esp32s3
idf.py build
idf.py -p COM13 flash
python ..\tools\cam_viewer.py COM13
```

> 查看器需要 Python 3 + `pyserial` + `Pillow`；串口波特率是 921600。

## 6. 实测结果

| 项目 | 结果 |
|:---|:---|
| JPEG 解码 | ≈ 50 ms |
| 人脸推理 | ≈ 190–250 ms |
| 端到端 | 约 3–4 fps（同时推流到电脑） |
| 舵机响应 | target 0/25/50/75/100% 对应 0/45/90/135/180°；手动测试实测 90°→151°→90° |
| 图像显示 | 电脑查看器实时显示，检测到人脸时画绿框并更新 target |

串口实测片段：

```text
F,5,0.19,0.536,0.542,0.184,0.267,52,93.6,0
F,9,0.23,0.642,0.535,0.191,0.287,61,109.8,0
F,23,0.25,0.361,0.435,0.172,0.246,40,72.0,0
```

## 7. 制作过程照片

**团队分工：**

| 成员 | 分工 |
|:---|:---|
| 吴昊东 | 方案设计、硬件接线、调试、程序设计 |
| 李顺凯 | 三维建模、3D 打印 |

本项目由吴昊东、李顺凯合作完成：吴昊东负责方案设计、硬件接线、调试和程序设计，李顺凯负责三维建模与 3D 打印。以下照片记录了两人合作建模、打印、装配和调试的过程。

<table>
<tr>
<td width="50%"><img src="../images/midterm-01.jpg" width="100%"><br><sub>在电脑前连接电路、检查接线并调试</sub></td>
<td width="50%"><img src="../images/midterm-02.jpg" width="100%"><br><sub>手持 3D 打印结构件与蓝色导轨，检查装配</sub></td>
</tr>
<tr>
<td width="50%"><img src="../images/midterm-03.jpg" width="100%"><br><sub>正面展示组装中的窗帘机构</sub></td>
<td width="50%"><img src="../images/midterm-04.jpg" width="100%"><br><sub>俯视装配：紫色外壳、蓝色滑轨与连接件</sub></td>
</tr>
<tr>
<td width="50%"><img src="../images/midterm-05.jpg" width="100%"><br><sub>对照三维模型与桌上的零件</sub></td>
<td width="50%"><img src="../images/midterm-06.jpg" width="100%"><br><sub>使用 Bambu Lab A1 打印蓝色结构件</sub></td>
</tr>
<tr>
<td width="50%"><img src="../images/midterm-07.jpg" width="100%"><br><sub>在电脑上查看/修改机构三维装配模型</sub></td>
<td width="50%"><img src="../images/midterm-08.jpg" width="100%"><br><sub>在西南交通大学犀浦校区 X9350 调试窗帘机构（团队合影）</sub></td>
</tr>
</table>

## 8. 调试中遇到的问题

1. **组件与 IDF 5.1 不兼容**：`usb_host_uvc` 新版用了 IDF 5.2 的宏；`esp-dl` 清单写死 5.0。按上节方式固定版本并打补丁后解决。
2. **摄像头枚举成功但收不到帧**：启动后 2.5 s 内无首帧就 stop/start 重试，第一次重试即恢复。
3. **`resize_scale=0.2` 检测总是空**：320×240 被缩成 64×48，模型直接返回空（仅 5 ms）。改为 1.0。
4. **PSRAM 分配失败导致重启**：帧缓冲按 614 KB×3 分配过大，显式改为 96 KB；RGB 缓冲强制放在 PSRAM，避免挤占内部 RAM 导致 UVC 传输分配失败。
5. **串口驱动未安装**：`uart_write_bytes` 报 driver error。在 `app_main` 中安装 UART0 驱动并切到 921600。
6. **舵机任务不响应**：舵机任务与人脸检测都在 core 1，低优先级任务被饿死；移到 core 0 后正常。
7. **阈值调整**：0.25 时漏检偏多；降到 0.12 检出明显增加但出现把身体当脸的大框。最终用 0.15 + 大框过滤。

## 9. 限制与后续

- 端到端 3–4 fps，适合窗帘这种慢速执行机构。
- 背光或侧脸时仍可能漏检；状态在 `F`/`N` 之间切换时目标保持、舵机平滑跟随。
- 多人场景目前只取置信度最高的人脸，后续可按"最大人脸 / 最近距离"选择。
- 下一步：接入窗帘机械结构，标定 0–100 与行程的对应关系，增加限位保护；舵机改用独立 5 V 供电。

#include <Arduino.h>
#include <TFT_eSPI.h>

TFT_eSPI tft = TFT_eSPI();

void setup()
{
    Serial.begin(115200);
    delay(500);
    Serial.println("TFT solid-color test");
#ifdef TFT_BL
    pinMode(TFT_BL, OUTPUT);
    digitalWrite(TFT_BL, TFT_BACKLIGHT_ON);
#endif
    tft.init();
    tft.setRotation(1);
    setup_t cfg;
    tft.getSetup(cfg);
    Serial.printf("TFT width=%d height=%d driver=0x%04x port=%d mosi=%d miso=%d clk=%d cs=%d dc=%d rst=%d led=%d freq=%d\n",
                  tft.width(), tft.height(), cfg.tft_driver, cfg.port,
                  cfg.pin_tft_mosi, cfg.pin_tft_miso, cfg.pin_tft_clk,
                  cfg.pin_tft_cs, cfg.pin_tft_dc, cfg.pin_tft_rst,
                  cfg.pin_tft_led, cfg.tft_spi_freq);
    tft.fillScreen(TFT_BLACK);
    Serial.println("fill BLACK");
    delay(1500);
    tft.fillScreen(TFT_RED);
    Serial.println("fill RED");
    delay(2500);
    tft.fillScreen(TFT_GREEN);
    Serial.println("fill GREEN");
    delay(2500);
    tft.fillScreen(TFT_BLUE);
    Serial.println("fill BLUE");
    delay(2500);
    tft.fillScreen(TFT_WHITE);
    Serial.println("fill WHITE");
    delay(1500);
    tft.fillScreen(TFT_BLACK);
    Serial.println("test loop starting");
}

void loop()
{
    static const uint16_t colors[] = {TFT_RED, TFT_GREEN, TFT_BLUE, TFT_BLACK, TFT_WHITE};
    static const char *names[] = {"RED", "GREEN", "BLUE", "BLACK", "WHITE"};
    static uint8_t i = 0;
    tft.fillScreen(colors[i]);
    Serial.printf("cycle %s\n", names[i]);
    i = (i + 1) % 5;
    delay(2000);
}

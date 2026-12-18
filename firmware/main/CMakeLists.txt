idf_component_register(SRCS "face_track.cpp"
                    INCLUDE_DIRS "."
                    REQUIRES usb_host_uvc esp_new_jpeg esp_dl
                    PRIV_REQUIRES esp_timer usb esp_psram driver)

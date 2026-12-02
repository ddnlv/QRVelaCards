# Roadmap / TODO

- [ ] **Test Chinese UI & T9 Pinyin on Real Hardware:** Verify CJK font rendering, layout spacing, and Pinyin candidate input on Xiaomi Smart Band 9 / 10 (`en-zh` build is currently untested on hardware).
- [ ] **Official Xiaomi Store Publishing:** Investigate submitting the QuickApp to the official Xiaomi IoT / Vela App Store for convenient one-tap installation for all users. *(Note: On Global firmware of Band 9/10, Xiaomi disabled the `THIRDPARTY_APP` Bluetooth service even though the QuickJS runtime exists; official store distribution is currently the only potential path for Global devices).*
- [ ] **System App / HyperOS Widget Research:** Explore building a native NuttX module (`insmod` via Lua watchface engine or `vela_ap.bin` patch, as researched by `@m0tral`) to register a native `miwear_app_t` widget in the watchface carousel.
- [ ] **Phone Companion-less Sync (`@system.fetch`):** Lightweight web page / local HTTP script to scan barcodes with a phone camera and push them to the band via the Mi Fitness Bluetooth HTTP bridge without installing a companion Android APK.

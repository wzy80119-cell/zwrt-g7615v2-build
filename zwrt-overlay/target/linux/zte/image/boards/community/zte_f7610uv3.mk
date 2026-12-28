# SPDX-License-Identifier: GPL-2.0-only
#
# ZTE ZXHN F7610UV3 (HW V3.0, vid=0x53):
#  - ZX279133 (dual Cortex-A53), 512 MiB DDR (32 MiB Wi-Fi WOE @ 0x93000000).
#  - 256 MiB SPI-NAND: 16 MiB raw FIT kernel @ 0x01700000 + 217 MiB shared
#    dynamic UBI @ 0x02700000 (linux,ubi: rootfs + rootfs_data).
#  - 4x 1GbE internal GE PHYs 0xa..0xd (MDIO0 -> lan1..lan4), no external 2.5G PHY.
#  - Multi-protocol XG-PON/GPON/XGS-PON/1G-EPON/10G-EPON on I2C1 pads
#    gpio0.9 (SCL) / gpio0.10 (SDA).
#  - MediaTek MT7916 DBDC Wi-Fi 6 (PCIe0/PCIe1) via mt76/mac80211.

define Device/zte_f7610uv3
  $(Device/zte-xgpon-onu-nand-ubi)
  DEVICE_VENDOR := ZTE
  DEVICE_MODEL := ZXHN F7610UV3
  DEVICE_DTS := zx279133-zte-f7610uv3
  KERNEL_SIZE := 16384k
  DEVICE_PACKAGES += \
	kmod-mt7915e \
	kmod-mt7916-firmware \
	wpad-openssl \
	zte-wlan-caldata \
	$(ZTE_WIFI_MESH_PACKAGES)
  SUPPORTED_DEVICES := zte,f7610uv3 zte,zxhn-f7610uv3
endef
TARGET_DEVICES += zte_f7610uv3

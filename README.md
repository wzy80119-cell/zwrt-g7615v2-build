# ZWRT ZTE G7615V2 / F7610UV3 云编译

GitHub Actions 编译 [fxfall/ZWRT](https://github.com/fxfall/ZWRT)（ImmortalWrt 25.12 / Linux 7.3.10）同一份上游源码下的两个板级固件：

- `zte_g7615v2`：联通 G7615V2（vid=77）
- `zte_f7610uv3`：ZTE ZXHN F7610UV3（HW V3.0，vid=0x53）

- 源码提交：以 `.zwrt-ref` 为准（当前指向 `c5764c3e848919c5e3c1ffaf8b5f1630f5f5dc76`，next 分支）
- 触发：push 到 `main`（仅 `.github/`、`README.md` 除外）、Actions 手动（可勾选强制重编），或由外部定时器（NAS `192.168.3.106` 的 systemd timer `zwrt-dispatch.timer`，脚本 `/usr/local/sbin/zwrt-dispatch`）每天 **06:00 / 12:00 / 18:00（北京时间）** 调用 `workflow_dispatch` API 检查 fxfall/ZWRT `next`（GitHub 自身 `schedule` 已移除）；有新提交时按最新提交编译，成功后自动把 `.zwrt-ref` 更新为该提交
- 版本号规则：每次构建生成 `vYYYY.MM.DD-build<N>`（北京时间日期 + Actions 构建序号），通过 `CONFIG_VERSION_CODE` 写入固件，可在 `DISTRIB_REVISION` / `DISTRIB_DESCRIPTION` 中看到；Release tag 仍为 `g7615v2-build-<N>`
- 中文发布说明：每次构建自动运行 `scripts/gen_release_notes.py`，生成 `RELEASE_NOTES.md`（含版本号、上游提交区间、按模块分类的中文更新说明、两台设备各自的默认配置、产物列表与刷机提示），并作为 Release 正文和附件；`VERSION.txt` 记录版本号
- 配置：`config/base.config`（target + 两个设备）+ `config/extras.config`（包）
  - PassWall(+Hysteria)、iStore、UPnP、WOL、DDNS（阿里/CF/DNSPod/华为云）、DiskMan、zh-cn
  - 诊断/终端：ttyd + LuCI、iperf3、htop、conntrack、lsof、strace、screen、uboot-envtools
- 根目录 overlay：`files/` 编译前拷入 `ZWRT/files/`（两台设备共用）
  - `usr/sbin/fttr-debug`：FTTR/PON 只读诊断脚本（status/bundle/watch/probe-i2c/hw-diag/capture）
  - `etc/uci-defaults/99-fttr-debug-defaults`：`system.log_size` 128 → 1024 KiB
  - `etc/uci-defaults/99-zz-zte-router-defaults`：`zte,g7615v2` 与 `zte,f7610uv3` 首次开机均套用同一套路由器默认配置（lan1=WAN，LAN 192.168.100.1/24 + IPv6 PD /64，DHCPv4/v6/RA，WiFi WPA2 密码 `pp999999`，prplMesh/EasyMesh 自动组网关闭，root 密码 `password`）；br-lan 端口与 WiFi 名称按硬件区分：G7615V2 为 `fttr0 lan2 lan3 lan4` + `7615_2.4G`/`7615_5G`，F7610UV3 为 `lan2 lan3 lan4` + `7610_2.4G`/`7610_5G`；保留配置升级时不覆盖
  - `config/extras.config` 里的插件（PassWall+Hysteria、iStore、UPnP、WOL、DDNS、DiskMan、ttyd、iperf3/htop/conntrack/lsof/strace/screen 等）对两台设备共用；G7615V2 额外带硬件专属的 `kmod-zte-zx279201` / `zte-fttrd` / `luci-app-zte-fttr`
- 板级 overlay：`zwrt-overlay/` 编译前拷入 `ZWRT/`，按上游“Add 2 Files & Run”规则只补两个 drop-in 文件（无需改上游 Makefile/Config.in/CI）：
  - `target/linux/zte/files/arch/arm64/boot/dts/zte/zx279133-zte-f7610uv3.dts`：F7610UV3 设备树（上游 DTS Makefile 自动编译 `*.dts`）
  - `target/linux/zte/image/boards/community/zte_f7610uv3.mk`：F7610UV3 镜像/包定义，复用 `$(Device/zte-xgpon-onu-nand-ubi)`（上游 image Makefile 自动包含 `image/boards/community/*.mk`）
  - 上游 `fxfall/ZWRT` `next` 每次更新后，构建都会把这 2 个文件叠到新源码上，两个设备一起编译；只有上游板级接口发生不兼容变化时才需要同步调整该 overlay
- initramfs：构建后由 `scripts/patch_initramfs_init.py` 逐个改写两台设备 FIT 里的 `/init` 为最小 `exec /sbin/init`（512 MiB 板子上原版 tmpfs 拷贝会 OOM），并重算 crc32/sha1/sha256；每台原版保留为 `*.unpatched.itb`
- 产物：Actions artifact `zwrt-g7615v2-firmware` 与 Release `g7615v2-build-<run>`
  - `zwrt-zte-zx279133-zte_g7615v2-initramfs.itb` / `zwrt-zte-zx279133-zte_f7610uv3-initramfs.itb`：已补 `/init`，可直接 TTL + TFTP 内存启动
  - `zwrt-zte-zx279133-zte_g7615v2-initramfs.unpatched.itb` / `zwrt-zte-zx279133-zte_f7610uv3-initramfs.unpatched.itb`：原版 `/init`（仅供对照）
  - `zwrt-zte-zx279133-zte_g7615v2-squashfs-sysupgrade.bin` / `zwrt-zte-zx279133-zte_f7610uv3-squashfs-sysupgrade.bin`：持久化固件（在内存版里 `sysupgrade -n`，或在现有 ZWRT 上 `sysupgrade`）
  - 两台各自的 `.manifest`，以及共用 `config.buildinfo`、`feeds.buildinfo`、`version.buildinfo`、`VERSION.txt`、`RELEASE_NOTES.md`、`SHA256SUMS.release`
- 构建日志 artifact：`zwrt-g7615v2-build-logs`（`build.log` / `build-retry.log` / `config.final` / `patch-initramfs.log`）
- 刷机步骤与 TTL 接线见 fxfall/ZWRT `docs/flashing/ttl-flash-g7615v2.md`

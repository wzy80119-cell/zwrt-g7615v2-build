# ZWRT ZTE G7615V2 云编译

GitHub Actions 编译 [fxfall/ZWRT](https://github.com/fxfall/ZWRT)（ImmortalWrt 25.12 / Linux 7.3.10）的 `zte_g7615v2`（联通 G7615V2，vid=77）固件。

- 源码提交：以 `.zwrt-ref` 为准（当前指向 `c5764c3e848919c5e3c1ffaf8b5f1630f5f5dc76`，next 分支）
- 触发：push 到 `main`（仅 `.github/`、`README.md` 除外）、Actions 手动（可勾选强制重编），或由外部定时器（NAS `192.168.3.106` 的 systemd timer `zwrt-dispatch.timer`，脚本 `/usr/local/sbin/zwrt-dispatch`）每天 **06:00 / 12:00 / 18:00（北京时间）** 调用 `workflow_dispatch` API 检查 fxfall/ZWRT `next`（GitHub 自身 `schedule` 已移除）；有新提交时按最新提交编译，成功后自动把 `.zwrt-ref` 更新为该提交
- 版本号规则：每次构建生成 `vYYYY.MM.DD-build<N>`（北京时间日期 + Actions 构建序号），通过 `CONFIG_VERSION_CODE` 写入固件，可在 `DISTRIB_REVISION` / `DISTRIB_DESCRIPTION` 中看到；Release tag 为 `g7615v2-build-<N>`
- 中文发布说明：每次构建自动运行 `scripts/gen_release_notes.py`，生成 `RELEASE_NOTES.md`（含版本号、上游提交区间、按模块分类的中文更新说明、默认配置、产物列表与刷机提示），并作为 Release 正文和附件；`VERSION.txt` 记录版本号
- 配置：`config/base.config`（target）+ `config/extras.config`（包）
  - PassWall(+Hysteria)、iStore、UPnP、WOL、DDNS（阿里/CF/DNSPod/华为云）、DiskMan、zh-cn
  - 诊断/终端：ttyd + LuCI、iperf3、htop、conntrack、lsof、strace、screen、uboot-envtools
- 根目录 overlay：`files/` 编译前拷入 `ZWRT/files/`
  - `usr/sbin/fttr-debug`：FTTR/PON 只读诊断脚本（status/bundle/watch/probe-i2c/hw-diag/capture）
  - `etc/uci-defaults/99-fttr-debug-defaults`：`system.log_size` 128 → 1024 KiB
  - `etc/uci-defaults/99-zz-g7615v2-router-defaults`：首次开机默认配置为路由器模式（lan1=WAN，LAN 192.168.100.1/24 + IPv6 PD /64，DHCPv4/v6/RA，WiFi `7615_2.4G`/`7615_5G` 密码 `pp999999`，prplMesh/EasyMesh 自动组网关闭，root 密码 `password`）；保留配置升级时不覆盖
- initramfs：构建后由 `scripts/patch_initramfs_init.py` 改写 FIT 里的 `/init` 为最小 `exec /sbin/init`（512 MiB 板子上原版 tmpfs 拷贝会 OOM），并重算 crc32/sha1/sha256；原版保留为 `*.unpatched.itb`
- 产物：Actions artifact `zwrt-g7615v2-firmware` 与 Release `g7615v2-build-<run>`
  - `zwrt-zte-zx279133-zte_g7615v2-initramfs.itb`：已补 `/init`，可直接 TTL + TFTP 内存启动
  - `zwrt-zte-zx279133-zte_g7615v2-initramfs.unpatched.itb`：原版 `/init`（仅供对照）
  - `zwrt-zte-zx279133-zte_g7615v2-squashfs-sysupgrade.bin`：持久化固件（在内存版里 `sysupgrade -n`，或在现有 ZWRT 上 `sysupgrade`）
  - `.manifest`、`config.buildinfo`、`feeds.buildinfo`、`version.buildinfo`、`VERSION.txt`、`RELEASE_NOTES.md`、`SHA256SUMS.release`
- 构建日志 artifact：`zwrt-g7615v2-build-logs`（`build.log` / `build-retry.log` / `config.final` / `patch-initramfs.log`）
- 刷机步骤与 TTL 接线见 fxfall/ZWRT `docs/flashing/ttl-flash-g7615v2.md`

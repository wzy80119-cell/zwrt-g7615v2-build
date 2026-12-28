#!/usr/bin/env python3
"""Generate Chinese release notes for ZWRT G7615V2 / F7610UV3 cloud builds."""
import argparse
import json
import os
import sys
import urllib.request
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

CATEGORY_RULES = [
    ("文档", ("docs(", "docs:", "doc:", "documentation", "readme")),
    ("IPTV 组播", ("iptv", "msd", "multicast", "igmp", "组播")),
    ("Mesh 组网", ("zmesh", "prplmesh", "easymesh", "mesh")),
    ("WiFi 无线", ("mt76", "mt7915", "hostapd", "mac80211", "wifi", "wireless", "wlan")),
    ("LuCI 与界面", ("luci", "web", "ui")),
    ("中兴平台与有线网络", ("zx279133", "zte:", "pon", "gpon", "xgpon", "dts",
                          "ethernet", "switch", "bridge", "vlan")),
    ("内核与系统", ("kernel", "linux", "procd", "init")),
]


def _match_category(text):
    for name, keys in CATEGORY_RULES:
        if any(k in text for k in keys):
            return name
    return None


def classify(subject, body):
    lower_subject = subject.lower()
    return (
        _match_category(lower_subject)
        or _match_category(body.lower())
        or "其他更新"
    )


def fetch_commits(repo, base, ref, token):
    if not base or not ref or base == ref:
        return []
    url = f"https://api.github.com/repos/{repo}/compare/{base}...{ref}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "zwrt-build-release-notes",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
        commits = []
        for item in data.get("commits", []):
            message = item.get("commit", {}).get("message", "")
            commits.append({
                "sha": item.get("sha", ""),
                "subject": (message.splitlines() or [""])[0],
                "body": message,
                "url": item.get("html_url", ""),
            })
        return commits
    except Exception as exc:  # noqa: BLE001
        print(f"WARNING: failed to fetch compare {base}...{ref}: {exc}", file=sys.stderr)
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--base-ref", required=True)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--repo", default="fxfall/ZWRT")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    commits = fetch_commits(args.repo, args.base_ref, args.ref, token)
    now = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")

    lines = [
        f"# ZWRT G7615V2 / F7610UV3 固件 {args.version}",
        "",
        f"- 固件版本号：`{args.version}`",
        f"- 构建编号：build {args.build}",
        f"- 上游源码：`{args.repo}@{args.ref}`（`{args.ref[:7]}`）",
    ]
    if args.base_ref and args.base_ref != args.ref:
        lines.append(f"- 更新基线：`{args.base_ref[:7]}` → `{args.ref[:7]}`")
    else:
        lines.append(f"- 更新基线：无上游变更（`{args.ref[:7]}` 重新构建）")
    lines += [
        f"- 构建时间：{now}（北京时间）",
        "",
        "## 本次更新说明",
        "",
    ]

    if commits is None:
        lines.append("> 上游提交列表获取失败，请直接查看上游仓库的提交记录。")
        lines.append("")
    elif not commits:
        lines.append("本次未检测到新的上游提交，主要变化为构建配置或发布规则更新。")
        lines.append("")
    else:
        groups = OrderedDict()
        for commit in commits:
            category = classify(commit["subject"], commit["body"])
            groups.setdefault(category, []).append(commit)
        order = [
            "IPTV 组播", "Mesh 组网", "WiFi 无线", "LuCI 与界面",
            "中兴平台与有线网络", "内核与系统", "文档", "其他更新",
        ]
        summary = "、".join(
            f"{name} {len(groups[name])} 项" for name in order if name in groups
        )
        lines.append(
            f"本次共合入上游提交 **{len(commits)} 个**：{summary}。"
        )
        lines.append("")
        for name in order:
            if name not in groups:
                continue
            lines.append(f"### {name}（{len(groups[name])} 项）")
            for commit in groups[name]:
                subject = commit["subject"].strip()
                sha = commit["sha"][:7]
                if commit["url"]:
                    lines.append(f"- {subject}（[提交 `{sha}`]({commit['url']})）")
                else:
                    lines.append(f"- {subject}（`{sha}`）")
            lines.append("")

    lines += [
        "## 固件默认配置（首次开机或 `sysupgrade -n` 后生效）",
        "",
        "### 路由器默认配置（两台设备共用）",
        "",
        "- 管理地址：`192.168.100.1/24`，开启 DHCPv4 / DHCPv6 / RA，IPv6 PD 前缀长度 `/64`",
        "- 网络接口：`lan1` 作为 WAN（DHCPv4 + DHCPv6）；LAN 桥：G7615V2 为 `fttr0 lan2 lan3 lan4`，F7610UV3 为 `lan2 lan3 lan4`",
        "- WiFi：G7615V2 为 `7615_2.4G` / `7615_5G`，F7610UV3 为 `7610_2.4G` / `7610_5G`；WPA2-PSK，密码 `pp999999`",
        "- 管理登录：`root` / `password`",
        "- prplMesh / EasyMesh 自动组网默认关闭；保留配置升级（`sysupgrade`）不会覆盖现有配置",
        "",
        "### 预装插件（两台设备共用）",
        "",
        "- PassWall（含 Hysteria）、iStore、UPnP、WOL、DDNS（阿里/Cloudflare/DNSPod/华为云）、DiskMan",
        "- 诊断/终端：ttyd + LuCI、iperf3、htop、conntrack、lsof、strace、screen、uboot-envtools",
        "- G7615V2 额外包含硬件专属的 `kmod-zte-zx279201`、`zte-fttrd`、`luci-app-zte-fttr`（F7610UV3 无此硬件）",
        "",
        "## 发布文件",
        "",
        "G7615V2：",
        "",
        "- `zwrt-zte-zx279133-zte_g7615v2-squashfs-sysupgrade.bin`：持久化固件（常规升级/恢复出厂升级）",
        "- `zwrt-zte-zx279133-zte_g7615v2-initramfs.itb`：已补 `/init`，支持 TTL + TFTP 内存启动",
        "- `zwrt-zte-zx279133-zte_g7615v2-initramfs.unpatched.itb`：原版 initramfs（仅供对照）",
        "- `zwrt-zte-zx279133-zte_g7615v2.manifest`",
        "",
        "F7610UV3：",
        "",
        "- `zwrt-zte-zx279133-zte_f7610uv3-squashfs-sysupgrade.bin`：持久化固件（常规升级/恢复出厂升级）",
        "- `zwrt-zte-zx279133-zte_f7610uv3-initramfs.itb`：已补 `/init`，支持 TTL + TFTP 内存启动",
        "- `zwrt-zte-zx279133-zte_f7610uv3-initramfs.unpatched.itb`：原版 initramfs（仅供对照）",
        "- `zwrt-zte-zx279133-zte_f7610uv3.manifest`",
        "",
        "共用：`config.buildinfo`、`feeds.buildinfo`、`version.buildinfo`、`VERSION.txt`、`SHA256SUMS.release`、`RELEASE_NOTES.md`",
        "",
        "## 刷机提示",
        "",
        "```sh",
        "# G7615V2：保留现有配置升级",
        "sysupgrade /tmp/zwrt-zte-zx279133-zte_g7615v2-squashfs-sysupgrade.bin",
        "# G7615V2：恢复出厂默认配置升级",
        "sysupgrade -n /tmp/zwrt-zte-zx279133-zte_g7615v2-squashfs-sysupgrade.bin",
        "# F7610UV3：保留现有配置升级",
        "sysupgrade /tmp/zwrt-zte-zx279133-zte_f7610uv3-squashfs-sysupgrade.bin",
        "# F7610UV3：恢复出厂默认配置升级",
        "sysupgrade -n /tmp/zwrt-zte-zx279133-zte_f7610uv3-squashfs-sysupgrade.bin",
        "```",
        "",
        "刷机前请用 `sha256sum` 与 `SHA256SUMS.release` 核对文件。",
        "",
    ]

    out_path = args.out
    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    print(f"Wrote Chinese release notes to {out_path}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 GitHub REST API 推送当前树（github.com:443 被代理拦截时的备用通道）。

背景：本机代理只放行 api.github.com，`git push` 会 502；而远端 master 停在很早的
Rosoto 快照（.ros/旧名），增量 diff 套不上去（会 422 GitRPC::BadObjectState）。  # legacy-ok

2026-12-16 复核（v5.61.1 推送时）：**优先试直连 git 协议**，本机不经代理时
`git ls-remote`/`push` 会超时；但 Clash 类代理的 **socks5h** 通道可直通
github.com:443，一条命令即可推送**完整本地历史**（快照工具不再必需）：

    git -c http.proxy=socks5h://<proxy-host>:<mixed-port> push origin master

代理地址从 clashproxy MCP 的 `proxyUrl` 取（本机为 Clash mixed-port，同一端口
同时说 HTTP 与 SOCKS5；对本机实测 HTTP CONNECT 会 GnuTLS handshake failed，
socks5h 正常）。只有 socks5h/直连都不通时才用本脚本的 Git Data API 快照通道
（快照提交只有一个父提交，远端会丢本地逐笔历史；本地详细历史仍留在开发分支）。

做法：
1. `git ls-tree -r HEAD` 取**完整树**（path/mode/sha）；
2. 远端已有同 sha 的 blob 直接复用，其余逐个 POST /git/blobs；
3. POST /git/trees（**不带 base_tree**，即整棵树替换）；
4. POST /git/commits，parents = [远端 master]（快照提交，不重写远端历史；
   本地提交对象不在远端，不能当 parent —— 会 422）；
5. PATCH refs/heads/master。本地详细历史留在开发分支（如 rename/quelmara）。

安全阀（v5.61.1 起）：
  * `--dry-run`：只做 GET 与本地统计，打印"远端已有 blob / 待上传 / 提交消息"，
    不 POST/PATCH 任何对象，也不动本地 ref；
  * `--no-local-align`：推完**不**把本地 master update-ref 到快照提交。默认仍保留
    旧行为（本地 master 对齐快照）以兼容"本地就是快照分支"的旧工作流；当本地
    master 带着自己的详细历史（或 master 正在主工作树被检出）时必须加这个开关，
    否则会把本地 master 历史换成快照提交（快照树与本地树相同，工作区内容不变）。

不变式：快照树的 sha 必然等于本地 `git rev-parse HEAD^{tree}` —— 树条目就是本地
`ls-tree` 原样（blob sha 是内容哈希，远端已有同 sha 就复用）。推送后可用
`GET /repos/<repo>/git/commits/<新sha>` 断言 `tree.sha` == 本地树 sha。
"""
import argparse
import base64
import json
import pathlib
import subprocess
import sys
import urllib.error
import urllib.request

# 仓库名。**优先从 origin 的 URL 推导**，这样仓库改名后不用再改脚本；
# 推导不出来才退回这个常量（与当前仓库名一致）。
REPO_FALLBACK = "MonthZifang/Quelmara"
API = "https://api.github.com"


def sh(*args, **kw):
    return subprocess.run(args, capture_output=True, text=True, **kw).stdout


def repo_from_origin():
    """从 `git remote get-url origin` 推 `owner/name`；推不出返回 None。"""
    url = sh("git", "remote", "get-url", "origin").strip()
    if not url:
        return None
    # https://github.com/owner/name.git  |  git@github.com:owner/name.git
    for pat in ("github.com/", "github.com:"):
        if pat in url:
            tail = url.split(pat, 1)[1]
            if tail.endswith(".git"):
                tail = tail[:-4]
            parts = tail.split("/")
            if len(parts) >= 2 and parts[0] and parts[1]:
                return parts[0] + "/" + parts[1]
    return None


REPO = repo_from_origin() or REPO_FALLBACK


def token():
    out = sh("git", "credential", "fill",
             input="protocol=https\nhost=github.com\n\n")
    for ln in out.splitlines():
        if ln.startswith("password="):
            return ln.split("=", 1)[1]
    raise SystemExit("没有可用的 GitHub 凭据（git credential fill 返回空）")


TOK = token()


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + TOK)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "quelmara-push")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            raw = r.read().decode("utf-8", "replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        raise SystemExit(f"{method} {path} -> {e.code}: {detail}")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="用 GitHub REST API 把当前 HEAD 的整棵树推成远端 master 快照提交")
    ap.add_argument("--dry-run", action="store_true",
                    help="只统计并打印计划（不发 POST/PATCH，不动本地 ref）")
    ap.add_argument("--no-local-align", action="store_true",
                    help="推送后不把本地 master update-ref 到快照提交"
                         "（本地 master 有详细历史或正被检出时必须加）")
    ap.add_argument("--message-file", default="build/_merge_msg.txt",
                    help="提交消息文件（存在则优先于 HEAD 的提交消息）")
    args = ap.parse_args(argv)

    head = sh("git", "rev-parse", "HEAD").strip()
    # 提交消息：优先用 build/_merge_msg.txt（整棵树的合并提交要写清来龙去脉）
    mp = pathlib.Path(args.message_file)
    msg = (mp.read_text(encoding="utf-8").rstrip("\n") if mp.exists()
           else sh("git", "log", "-1", "--format=%B").rstrip("\n"))
    an = sh("git", "log", "-1", "--format=%an").strip()
    ae = sh("git", "log", "-1", "--format=%ae").strip()
    ad = sh("git", "log", "-1", "--format=%aI").strip()

    ref = api("GET", f"/repos/{REPO}/git/ref/heads/master")
    base_sha = ref["object"]["sha"]
    base = api("GET", f"/repos/{REPO}/git/commits/{base_sha}")
    print(f"仓库 {REPO}｜远端 master = {base_sha[:10]}")

    rtree = api("GET", f"/repos/{REPO}/git/trees/{base['tree']['sha']}?recursive=1")
    remote = {e["path"]: e["sha"] for e in rtree["tree"] if e["type"] == "blob"}
    print(f"远端已有 blob {len(remote)} 个")

    entries = []
    lines = subprocess.run(["git", "-c", "core.quotePath=false", "ls-tree", "-r", "-z", "HEAD"],
                           capture_output=True).stdout.split(b"\x00")
    rows = []
    for ln in lines:
        if not ln:
            continue
        meta, path = ln.split(b"\t", 1)
        mode, _typ, sha = meta.decode().split()
        rows.append((mode, path.decode("utf-8", "surrogateescape"), sha))
    print(f"本地文件 {len(rows)} 个")
    local_tree = sh("git", "rev-parse", "HEAD^{tree}").strip()
    print(f"本地 HEAD {head[:10]}｜tree = {local_tree[:10]}")

    new_blobs = [r for r in rows if remote.get(r[1]) != r[2]]
    print(f"待上传/更新 blob {len(new_blobs)} 个（其余复用远端）")
    if args.dry_run:
        print("---- dry-run：不写入远端，也不动本地 ref ----")
        print(f"将创建快照提交：parent = {base_sha[:10]}，tree 应 = {local_tree}")
        print("提交消息（前 20 行）：")
        for ln in msg.splitlines()[:20]:
            print("  | " + ln)
        return 0

    uploaded = 0
    for i, (mode, path, sha) in enumerate(rows, 1):
        if remote.get(path) == sha:
            entries.append({"path": path, "mode": mode, "type": "blob", "sha": sha})
            continue
        raw = subprocess.run(["git", "cat-file", "blob", sha], capture_output=True).stdout
        b = api("POST", f"/repos/{REPO}/git/blobs",
                {"content": base64.b64encode(raw).decode(), "encoding": "base64"})
        entries.append({"path": path, "mode": mode, "type": "blob", "sha": b["sha"]})
        uploaded += 1
        if i % 25 == 0:
            print(f"  {i}/{len(rows)}（新上传 {uploaded}）")
    print(f"上传完成：新增/更新 blob {uploaded} 个")

    tree = api("POST", f"/repos/{REPO}/git/trees", {"tree": entries})
    print(f"tree = {tree['sha'][:10]}")
    commit = api("POST", f"/repos/{REPO}/git/commits",
                 # 单亲：只挂远端旧 head（本地提交对象不在远端，作 parent 会 422）
                 {"message": msg, "tree": tree["sha"], "parents": [base_sha],
                  "author": {"name": an, "email": ae, "date": ad},
                  "committer": {"name": an, "email": ae, "date": ad}})
    api("PATCH", f"/repos/{REPO}/git/refs/heads/master",
        {"sha": commit["sha"], "force": False})
    print(f"远端 master -> {commit['sha']}")

    # 快照树的 sha 必须等于本地树；不等说明上传/建树出了偏差，立刻报出来
    got = api("GET", f"/repos/{REPO}/git/commits/{commit['sha']}")
    tree_ok = got["tree"]["sha"] == local_tree
    print("远端快照 tree = %s（%s 本地树）"
          % (got["tree"]["sha"][:10], "==" if tree_ok else "!=!"))

    if args.no_local_align:
        print("--no-local-align：未改本地 ref（本地 master 历史保持原样）")
    else:
        sh("git", "update-ref", "refs/heads/master", commit["sha"])
        print("本地 master 已对齐（工作区内容不变）：",
              sh("git", "rev-parse", "HEAD").strip()[:10])
    if not tree_ok:
        print("FAIL：远端快照树与本地树不一致（不要当成推送成功）")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

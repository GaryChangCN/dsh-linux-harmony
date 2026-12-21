# 构建

本机需要 Python 3.12 以上、Git、GitHub CLI、OpenSSL 3、zstd、pkg-config、Clang 和 HarmonyOS 26 工具链。设置 `DEVECO_SDK_HOME`，将 ohpm 和 hvigorw 加入 PATH。初始化 `git submodule update --init`。构建脚本在工程根目录执行。

编译目标为 API 26，最低运行版本为 HarmonyOS 6.1.1（API 24）。连接设备签名时，脚本会在传输 HAP 前核对手机的 API 级别和包内最低版本。离线签名无法核对手机版本。

## ARM64 构建

在自己的仓库中配置 RSA 接收证书。私钥留在本机，公开证书的 DER Base64 放在 Actions 变量 `HARMOSAIL_BUILD_RECIPIENT`。工件接收密钥和鸿蒙应用签名密钥分开管理。已有密钥时不要覆盖。

```sh
mkdir -p .local/transfer
if [ ! -e .local/transfer/key.pem ] && [ ! -e .local/transfer/cert.pem ]; then
  (umask 077 && openssl req -x509 -newkey rsa:3072 -nodes -days 30 \
    -subj /CN=DSH-local-build -keyout .local/transfer/key.pem -out .local/transfer/cert.pem)
fi
openssl x509 -in .local/transfer/cert.pem -outform DER | openssl base64 -A | gh variable set HARMOSAIL_BUILD_RECIPIENT
gh workflow run full-hap.yml --ref main -f component=all
```

`kernel` 只构建内核、设备和 SDK，`alpine` 只构建 Alpine、DSH 缓存与绑定该镜像的 AOT 包。默认 all 并行构建内核和 Alpine，等待镜像就绪后生成 AOT 代码包，再用真实 UML 启动镜像并检查终端、AOT 计数和 DSH 网页。每个组件单独加密，保留一天。使用实际构建的提交和工作流编号下载对应组件。默认仓库见 `scripts/receive.py`，fork 需改成自己的仓库名。下载器验证工作流路径、提交、文件大小及 SHA-256，用同一命令可以续传。

```sh
python3 scripts/receive.py "$KERNEL_RUN" kernel --ref "$KERNEL_REV" --jobs 8
python3 scripts/receive.py "$ALPINE_RUN" alpine --ref "$ALPINE_REV" --jobs 8
python3 scripts/link.py ".work/cloud/$KERNEL_RUN/kernel/payload/sdk" ".work/cloud/$ALPINE_RUN/alpine/payload"
python3 scripts/build.py --runtime .work/linked/runtime.zip
```

端口映射要求网络库导出 `dsh_tcp_ports`。旧 runtime.zip 需要用本版本的 `scripts/link.py` 或对应 Beta 重链流程重新生成，可以复用原配套内核 SDK、Alpine 和 AOT 包。无需更改可写盘。

只使用自己的可信工作流输出。必须匹配鸿舟子模块提交和 ABI。禁止混用不同批次的 Alpine 和 AOT 包。构建后检查 `.work/packages/DSHLinux-unsigned.hap` 和同名 SHA-256 文件。

旧 Alpine 的 Koffi 同时包含两个 ABI，首次发消息可能使 Node 进程退出。发布前必须重新生成仅使用 musl 预编译库的 Alpine 镜像及其配套 AOT 包。旧镜像只重编 ArkTS 或重链网络库无法修复。发布检查会拒绝仍带该 glibc 预编译库或缺少 musl 预编译库的常规镜像。

## 可选的云端打包

在仓库 Actions Secrets 设置 `HARMOSAIL_PERF_CLI_URL`，指定与鸿舟同一 SHA-256 的华为 ARM64 命令行工具包。完整流水线的来宾自测通过后，若已配置工具链，会在同一 runner 中链接并加密未签名 HAP。没有此密钥时，使用上面的本机链接方法。

```sh
python3 scripts/receive.py "$RUN" hap --ref "$REV" --jobs 8
mkdir -p .work/packages
cp ".work/cloud/$RUN/hap/payload"/DSHLinux-unsigned.hap* .work/packages/
```

## 应用市场发布包

使用常规 ARM64 构建产出的内核、Alpine 和配套 AOT 包完成本机链接，然后运行以下命令。

```sh
python3 scripts/release.py --runtime .work/linked/runtime.zip
(cd .work/packages && shasum -a 256 -c DSHLinux-*-release-unsigned.app.sha256)
```

脚本拒绝检查点实验和 Beta 镜像。它通过 Hvigor 的 release 模式生成 APP，检查包名、版本、权限、端口映射与 AOT 内容，用相同 NDK 的 `llvm-strip --strip-all` 复现发布库去符号处理，逐项比对运行库、磁盘和许可证。只有检查通过才输出带版本号的未签名 APP。调试 HAP 不能代替它。

本机签名时核对发布 Profile 的 `app_gallery` 分发类型、包名和证书，使用匹配的密钥库签署整个 APP。验签并核对嵌入的 Profile 和包内容后，再选择签名后的 APP 提交。密钥和密码只保存在本机受限目录。

## 本地调试签名

准备含目标设备、匹配包名的调试 Profile，保存至 `.local/debug.p7b`。连接一台授权手机。分别指定证书链、PKCS#12 密钥库、别名及密码文件。脚本检查 Profile、设备、摘要、完整运行时和签名结果，密钥库与密钥使用同一密码文件。不要把密码写在命令行中。若设备暂时未连接，已校验且只包含一台设备的调试 Profile 可以加 `--offline` 离线签名，安装时仍需连接对应设备。

```sh
python3 scripts/sign-debug.py --cert "$DEBUG_CERT" --store "$DEBUG_STORE" \
  --alias "$DEBUG_ALIAS" --password-file "$DEBUG_PASSWORD_FILE"
hdc -t "$TARGET" install -r .work/packages/DSHLinux-debug-signed.hap &&
  hdc -t "$TARGET" shell aa start -a EntryAbility -b cn.garychang.dshlinux
```

## 读取启动测量

```sh
gh workflow run full-hap.yml --ref main -f component=web
# 记录该次运行的编号和实际提交，等待任务完成。
python3 scripts/receive.py "$RUN" timings --ref "$REV"
cat ".work/cloud/$RUN/timings/payload/timings.json"
```

完整构建的计时数据也通过 `timings` 独立加密交付。若集成测试中途失败，已记录的阶段仍可读取。不同测试组的口径见[验收步骤](verification.md)。

## 联网 Beta 内测构建

在实验分支手动触发，保留工件加密及本机签名流程。此组合专用，不开启缓存对照或离线合成账号。

```sh
gh workflow run full-hap.yml --ref codex/linux-checkpoint -f component=all -f checkpoint=true -f beta=true -f compare_cache=false
```

仅在本机测试固定的内核和 Alpine 工件时，可用以下命令更新引导脚本并复用已绑定的 AOT 包。Beta 模式与 `--profile-check` 互斥。验收使用同一来源的连续构建，确认包内清单含 `checkpointBeta` 和 `checkpointRevision`，且不含合成账号脚本。仅覆盖安装，禁止卸载和清数据。

```sh
mkdir -p .work/sandbox
curl -fsSL https://dl-cdn.alpinelinux.org/alpine/v3.24/main/aarch64/bubblewrap-static-0.12.0-r0.apk -o .work/sandbox/bwrap.apk
echo '4c0382f9c08a133c260c189f9daee21a08f7069d09ea5aeb4da8ca122322da64  .work/sandbox/bwrap.apk' | shasum -a 256 -c -
python3 tests/checkpoint/relink.py --beta .work/cloud/50355797464/kernel/payload/sdk .work/cloud/50509649806/alpine/payload .work/beta-runtime
```

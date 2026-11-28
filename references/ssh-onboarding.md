# 通用 SSH 免密接入与环境探测指南

适用于 Windows 10/11（自带 OpenSSH）、macOS 与 Linux 本地终端。**原则：每台客户端生成一把独立密钥，不跨机器复制私钥，不向聊天记录暴露服务器密码。**

---

## 1. 本地生成 SSH 密钥对

```bash
# 检查本机是否已有密钥
ls -la ~/.ssh

# 生成新的 ed25519 密钥（推荐独立命名，便于日后按设备撤销）
mkdir -p ~/.ssh
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_hpc -N "" -C "agent-to-hpc"

# 预记录服务器主机指纹，避免首次连接交互卡顿
ssh-keyscan -T 5 -p <PORT> <HOST_IP_OR_DOMAIN> >> ~/.ssh/known_hosts

# 查看公钥（复制整行用于第 3 步）
cat ~/.ssh/id_ed25519_hpc.pub
```

---

## 2. 配置本地 `~/.ssh/config` 主机别名

在 `~/.ssh/config`（Windows 为 `C:\Users\<用户名>\.ssh\config`）追加一段配置：

```sshconfig
Host my-hpc
    HostName <HOST_IP_OR_DOMAIN>
    Port 22
    User <USERNAME>
    IdentityFile ~/.ssh/id_ed25519_hpc
    IdentitiesOnly yes
    ServerAliveInterval 60
    ServerAliveCountMax 3
```

---

## 3. 在目标服务器安全追加公钥（由用户在已有终端执行一次）

请用户登录已打开的 SSH 客户端（Xshell / MobaXterm / FinalShell / 终端），粘贴执行以下一行命令（使用 `>>` 追加，绝不覆盖已有公钥）：

```bash
mkdir -p ~/.ssh && chmod 700 ~/.ssh && echo '<整行 id_ed25519_hpc.pub 内容>' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys && echo "OK"
```

### 随时撤销权限
如不再允许该电脑免密登录，在服务器编辑 `~/.ssh/authorized_keys`，删除末尾注释包含 `agent-to-hpc` 的那一行即可立刻失效。

---

## 4. 连通性验证与远程只读环境探测

所有 Agent 调用远程命令时，务必带上 `-o BatchMode=yes`（禁止弹出密码交互卡死）和 `bash -lc`（确保加载 `/etc/profile`、`~/.bash_profile`、`~/.bashrc` 中的调度器与软件环境变量）：

```bash
# 1. 连通性验证
ssh -o BatchMode=yes -o ConnectTimeout=10 my-hpc 'bash -lc "whoami && hostname && pwd"'

# 2. 只读环境探测（调度器、硬件规格、软件路径）
ssh -o BatchMode=yes -o ConnectTimeout=10 my-hpc 'bash -lc "
echo === SCHEDULER ===
for c in sbatch squeue sinfo qsub qstat qhost pbsnodes pestat qa; do
  p=\$(command -v \$c 2>/dev/null)
  [ -n \"\$p\" ] && echo \"\$c -> \$p\"
done
echo === LOGIN NODE ===
lscpu 2>/dev/null | grep -E \"CPU\\(s\\):|Core\\(s\\)|Model name\" | head -n 5
free -h 2>/dev/null | head -n 2
echo === SOFTWARE ===
for s in g16 g09 formchk Multiwfn_noGUI Multiwfn orca vasp_std gmx xtb python3; do
  p=\$(command -v \$s 2>/dev/null)
  [ -n \"\$p\" ] && echo \"\$s -> \$p\"
done
"'
```

---

## 5. 常见故障排查

| 现象 | 原因与处理 |
|---|---|
| `Permission denied (publickey,...)` | 公钥尚未写入远端 `~/.ssh/authorized_keys`，或远端 `~`/`~/.ssh`/`authorized_keys` 权限过宽（需 `chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys`）。 |
| `Host key verification failed` | 服务器重装或 IP 复用导致指纹变化，核对管理员信息后清理 `~/.ssh/known_hosts` 对应行再重新 `ssh-keyscan`。 |
| `command not found`（如找不到 `qsub`/`sbatch`） | 远端非交互 Shell 未加载环境；改用 `bash -lc "..."` 或检查 `~/.bash_profile` 是否重置了 `PATH`。 |
| 校园网/内网 IP 超时 | 检查本机是否开启了代理/TUN 模式劫持了私有内网段，确认直连路由后再试。 |

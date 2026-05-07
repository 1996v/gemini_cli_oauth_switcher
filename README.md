# Gemini CLI OAuth 多账号切换工具

这是一个针对 Gemini CLI v0.41.1 的极简多账号切换工具。

它只保存和恢复 Gemini CLI 浏览器 OAuth 登录后生成的本地文件状态：

- `.gemini/oauth_creds.json`
- `.gemini/google_accounts.json`

它不会帮你登录 Google，不刷新 token，不监控额度，不自动切换，不安装 hooks，也不会热切换一个已经运行中的 Gemini CLI 会话。

## 推荐用法：中文菜单

在本仓库目录里运行：

```powershell
.\gprofiles.cmd
```

或者直接运行 Python 脚本，不带参数时也会进入中文菜单：

```powershell
python .\gemini_oauth_profiles.py
```

菜单内容如下：

```text
1. 保存当前 Gemini 登录状态为配置
2. 列出已保存配置
3. 切换到某个配置
4. 查看当前状态
5. 删除某个配置
6. 显示正在操作的 Gemini 凭据目录
0. 退出
```

## 浏览器 OAuth 多账号流程

假设你要保存两个账号：`work` 和 `personal`。

1. 运行 `gemini`。
2. 按 Gemini CLI 的提示通过浏览器 OAuth 登录账号 A。
3. 退出 Gemini CLI。
4. 运行 `.\gprofiles.cmd`。
5. 选择 `1`，输入配置名 `work`。
6. 再运行 `gemini`。
7. 在 Gemini CLI 里退出当前账号，并通过浏览器 OAuth 登录账号 B。
8. 退出 Gemini CLI。
9. 再运行 `.\gprofiles.cmd`。
10. 选择 `1`，输入配置名 `personal`。
11. 以后要切回账号 A 时，选择 `3`，输入 `work`。
12. 重新启动 `gemini`，让恢复后的账号状态生效。

注意：切换恢复的是磁盘上的凭据文件。已经打开的 Gemini CLI 进程通常不会自动重读这些文件，所以切换后请重启 Gemini CLI。

## 命令式用法

如果你更喜欢直接输入命令，也可以这样用：

```powershell
python .\gemini_oauth_profiles.py where
python .\gemini_oauth_profiles.py save work
python .\gemini_oauth_profiles.py list
python .\gemini_oauth_profiles.py switch work
python .\gemini_oauth_profiles.py current
python .\gemini_oauth_profiles.py delete work
```

也可以通过启动器传参：

```powershell
.\gprofiles.cmd list
.\gprofiles.cmd switch work
```

## 登录凭证保存在哪

Gemini CLI 当前正在使用的浏览器 OAuth 登录态在：

```text
<Gemini home>\.gemini\oauth_creds.json
<Gemini home>\.gemini\google_accounts.json
```

`<Gemini home>` 的规则和 Gemini CLI v0.41.1 一致：

- 如果设置了 `GEMINI_CLI_HOME`，就使用这个环境变量的值。
- 如果没有设置 `GEMINI_CLI_HOME`，就使用当前 Windows 用户目录，例如 `C:\Users\13778`。

所以默认情况下，活动登录态通常在：

```text
C:\Users\13778\.gemini\oauth_creds.json
C:\Users\13778\.gemini\google_accounts.json
```

如果设置了：

```powershell
$env:GEMINI_CLI_HOME = "E:\GeminiHome"
```

则活动登录态会变成：

```text
E:\GeminiHome\.gemini\oauth_creds.json
E:\GeminiHome\.gemini\google_accounts.json
```

本工具保存出来的多账号配置在：

```text
<Gemini home>\.gemini\oauth_profiles\<配置名>\
  oauth_creds.json
  google_accounts.json
  profile.json
```

切换前，工具还会把当前状态备份到：

```text
<Gemini home>\.gemini\oauth_profiles\.switch-backups\
```

可以用下面的命令查看当前工具正在操作哪个目录：

```powershell
.\gprofiles.cmd where
```

## FAQ

### 保存的登录状态和运行 `gemini` 的目录有关吗？

无关。

例如你在 `E:\Sln\MingYuan\ggfw`、`E:\Sln\MingYuan\javayxpt_2` 或 `C:\Users\13778` 里运行 `gemini`，只要使用的是同一个 Windows 用户，并且没有为不同 shell 设置不同的 `GEMINI_CLI_HOME`，Gemini CLI 最终都会使用同一份全局登录态：

```text
C:\Users\13778\.gemini\
```

因此在一个目录保存的账号配置，可以在另一个目录切换后继续使用。

### 支持 `GEMINI_CLI_HOME` 吗？

支持。

Gemini CLI v0.41.1 的 OAuth 文件路径规则是先看 `GEMINI_CLI_HOME`，再拼接 `.gemini`。本工具也按这个规则操作：

```text
%GEMINI_CLI_HOME%\.gemini\oauth_creds.json
%GEMINI_CLI_HOME%\.gemini\google_accounts.json
```

建议在 Windows 里把 `GEMINI_CLI_HOME` 设置成绝对路径。

### 检测到 Gemini CLI 正在运行时会怎样？

执行 `switch` 时，如果检测到可能有 `gemini` 进程正在运行，工具只会提示：

```text
需要重启 Gemini CLI 后生效
```

然后继续执行切换。

这是因为 Gemini CLI v0.41.1 会在进程内缓存 OAuth 客户端。磁盘文件已经切换成功，但已经打开的 Gemini CLI 会话通常不会立刻重新读取这些文件，所以需要关闭并重新打开 `gemini`。

### 真的能切换浏览器 OAuth 登录的 Google 账号吗？

普通文件存储模式下可以。

Gemini CLI v0.41.1 的浏览器 OAuth 登录态核心文件是：

- `oauth_creds.json`
- `google_accounts.json`

本工具保存和恢复这两个文件，所以可以在多个已保存账号之间切换。

### 哪些情况不支持？

本工具只处理浏览器 OAuth 的普通文件态，不处理这些认证方式或状态：

- `GEMINI_FORCE_ENCRYPTED_FILE_STORAGE=true` 下的加密/钥匙串存储
- API key
- `GOOGLE_APPLICATION_CREDENTIALS`
- MCP OAuth token
- A2A OAuth token
- Gemini CLI 设置、历史记录、扩展、内存文件等非登录态文件

如果检测到 `GEMINI_FORCE_ENCRYPTED_FILE_STORAGE=true`，本工具会拒绝运行，避免误以为文件切换已经生效。

## 与其他工具对比

只对比“保存和切换 Gemini CLI 登录态”这部分：

| 工具 | 最新版本 | 保存/切换内容 | `GEMINI_CLI_HOME` | 结论 |
| --- | --- | --- | --- | --- |
| Gemini-CLI-Auth-Manager | v2.5 | 主要切换 `oauth_creds.json`，并维护 `google_accounts.json` 状态；功能包含登录、额度、hooks、自动切换等 | 不支持，固定使用用户目录 `.gemini` | 版本较新，但功能明显更重 |
| Gemini-Account-Switcher | main / 1.0.0 | 只切换 `oauth_creds.json` | 不支持，固定使用用户目录 `.gemini` | 对 Gemini CLI v0.41.1 的双文件登录态不够完整 |
| 本工具 | 当前实现 | 完整保存和恢复 `oauth_creds.json` + `google_accounts.json` | 支持 | 更贴近“只做多账号保存/切换”的需求 |

本工具不追求功能最多，只追求对 Gemini CLI v0.41.1 浏览器 OAuth 文件态账号切换足够明确、简单、可检查。

## 安全提醒

`oauth_creds.json` 里包含 OAuth token/refresh token，属于敏感凭据。请把下面这些目录和文件当作敏感内容：

```text
<Gemini home>\.gemini\oauth_creds.json
<Gemini home>\.gemini\google_accounts.json
<Gemini home>\.gemini\oauth_profiles\
```

不要提交到任何 Git 仓库，不要同步到不可信网盘，不要发给别人。

## 测试

在本仓库目录里运行：

```powershell
python -m unittest .\test_gemini_oauth_profiles.py
python -m py_compile .\gemini_oauth_profiles.py .\test_gemini_oauth_profiles.py
```

测试使用临时 `GEMINI_CLI_HOME`，不会碰你的真实 Gemini 凭据。

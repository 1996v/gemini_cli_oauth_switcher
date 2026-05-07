# Gemini CLI OAuth 多账号切换工具

这是一个针对 Gemini CLI v0.41.1 的极简多账号切换工具。

它只保存和恢复 Gemini CLI 浏览器 OAuth 登录后生成的本地文件状态：

- `.gemini/oauth_creds.json`
- `.gemini/google_accounts.json`

它不会帮你登录 Google，不刷新 token，不监控额度，不自动切换，不安装 hooks，也不会热切换一个已经运行中的 Gemini CLI 会话。

## 推荐用法：中文菜单

在 PowerShell 里运行：

```powershell
.\gemini-oauth-profiles\gprofiles.cmd
```

或者直接运行 Python 脚本，不带参数时也会进入中文菜单：

```powershell
python .\gemini-oauth-profiles\gemini_oauth_profiles.py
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
4. 运行 `.\gemini-oauth-profiles\gprofiles.cmd`。
5. 选择 `1`，输入配置名 `work`。
6. 再运行 `gemini`。
7. 在 Gemini CLI 里退出当前账号，并通过浏览器 OAuth 登录账号 B。
8. 退出 Gemini CLI。
9. 再运行 `.\gemini-oauth-profiles\gprofiles.cmd`。
10. 选择 `1`，输入配置名 `personal`。
11. 以后要切回账号 A 时，选择 `3`，输入 `work`。
12. 重新启动 `gemini`，让恢复后的账号状态生效。

注意：切换恢复的是磁盘上的凭据文件。已经打开的 Gemini CLI 进程通常不会自动重读这些文件，所以切换后请重启 Gemini CLI。

## 命令式用法

如果你更喜欢直接输入命令，也可以这样用：

```powershell
python .\gemini-oauth-profiles\gemini_oauth_profiles.py where
python .\gemini-oauth-profiles\gemini_oauth_profiles.py save work
python .\gemini-oauth-profiles\gemini_oauth_profiles.py list
python .\gemini-oauth-profiles\gemini_oauth_profiles.py switch work
python .\gemini-oauth-profiles\gemini_oauth_profiles.py current
python .\gemini-oauth-profiles\gemini_oauth_profiles.py delete work
```

也可以通过启动器传参：

```powershell
.\gemini-oauth-profiles\gprofiles.cmd list
.\gemini-oauth-profiles\gprofiles.cmd switch work
```

## 文件保存位置

工具会跟随 Gemini CLI v0.41.1 的路径规则：

- 如果设置了 `GEMINI_CLI_HOME`，就使用 `%GEMINI_CLI_HOME%\.gemini`。
- 否则使用你的用户目录，例如 `C:\Users\13778\.gemini`。

已保存的配置会放在：

```text
.gemini\oauth_profiles\<配置名>\
  oauth_creds.json
  google_accounts.json
  profile.json
```

切换前，工具还会把当前状态备份到：

```text
.gemini\oauth_profiles\.switch-backups\
```

## 安全提醒

`oauth_creds.json` 里包含 OAuth token/refresh token，属于敏感凭据。请把 `.gemini\oauth_profiles` 当作敏感目录，不要提交到任何 Git 仓库，不要发给别人。

如果检测到 `GEMINI_FORCE_ENCRYPTED_FILE_STORAGE=true`，本工具会拒绝运行，因为 Gemini CLI 此时使用的是加密/钥匙串存储，不再是普通 `oauth_creds.json` 文件模式。

## 测试

```powershell
python -m unittest .\gemini-oauth-profiles\test_gemini_oauth_profiles.py
```

测试使用临时 `GEMINI_CLI_HOME`，不会碰你的真实 Gemini 凭据。

<p align="center"><img src="app/icon.png" width="120" alt="小克"></p>
<h1 align="center">会议数字人</h1>
<p align="center">小克能听懂中文会议，等人说完再接话，会后把结论和待办写进 Markdown。</p>
<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT">
  <img src="https://img.shields.io/badge/platform-macOS%20(Apple%20Silicon)-lightgrey" alt="macOS">
  <a href="https://github.com/fangsaturday6/meeting-avatar/actions/workflows/windows.yml"><img src="https://github.com/fangsaturday6/meeting-avatar/actions/workflows/windows.yml/badge.svg" alt="Windows x64 CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12-3776ab" alt="Python 3.11 | 3.12">
</p>

<p align="center">
  <img src="docs/images/listening.png" width="23%" alt="在听">
  <img src="docs/images/thinking.png" width="23%" alt="在想">
  <img src="docs/images/waiting.png" width="23%" alt="想发言">
  <img src="docs/images/speaking.png" width="23%" alt="在说">
</p>
<p align="center"><sub>在听 · 在想 · 想发言 · 在说</sub></p>

[快速安装](#安装) · [语音识别实测](#语音识别实测) · [配置通义千问](#配置通义千问) · [选择会议大脑](#切换会议大脑) · [会议记录](#会议记录) · [隐私](#隐私) · [开发接口](#接口)

**小克**是运行在电脑上的 AI 与会者。你可以带它参加当面讨论或线上会议，也可以让它单独入会。

- **开会时**，它在本机生成实时字幕、区分说话人。你可以随时打断它，也可以让它少说、只听。
- **需要查证时**，让它在后台查代码、找资料、翻之前的会议或做一版设计稿，完成后再向大家汇报。
- **散会后**，它按说话人整理逐句记录，把结论、待办和未决问题写进纪要。点击纪要里的时间就能跳回对应的对话。

实时字幕用本机 **SenseVoice**，无需百炼密钥。可选的**通义千问**负责会后重听。接话和写纪要由本机登录的 **Codex 或 Claude** 完成，会议文字会交给所选服务处理。

> **meeting-avatar** is a Mandarin-speaking AI meeting participant for macOS and Windows x64 (experimental).
> It transcribes speech locally, uses Codex or Claude for conversation and minutes, and can optionally send audio and glossary terms to Qwen for a second transcription after the meeting.

## 语音识别实测

**同一段三人抢话录音，开启通义千问重听后，最终逐句记录的字错率从 24.6% 降到 17.0%，下降 7.6 个百分点。**
两人对话也有改善。重听发生在散会后，开会时看到的字幕仍由本机生成。

| AliMeeting 公开录音 | 本机重听 · SenseVoice | 云端重听 · Qwen3-ASR-Flash | 字错率下降 |
|---|---:|---:|---:|
| 两人对话 · `R8009_M8018` | 11.0% | **8.6%** | 2.4 个百分点 |
| 三人抢话 · `R8008_M8013` | 24.6% | **17.0%** | 7.6 个百分点 |

上表是 2026-12-14 按项目完整流程跑出的结果，语音活动检测（VAD）阈值为 0.3。字错率（CER）越低越好，计算时把认错、多出和漏掉的字数相加，再除以人工转写字数。双方都去掉标点和语气词。这里比较逐句记录，不计入大模型润色后的整理稿。

### 同一段录音，和腾讯会议、飞书妙记比

三人录音从第 322 秒开始，约 8.2 分钟，人工转写 1,890 字。下表沿用 2026-11-19 保存的本机断句结果（VAD 阈值 0.5），并列出 12 月 14 日在同一段音频上做的千问实验。**这组实验与上表的断句参数和处理流程不同，数字应在各表内比较。**

| 转写方式 | 字错率 ↓ | 认错 | 多出 | 漏掉 | 说话人归属正确的时长占比 ↑ |
|---|---:|---:|---:|---:|---:|
| 小克 · SenseVoice 本机重听 | 31.6% | 125 | 19 | 453 | 82% |
| 腾讯会议 | 25.7% | 134 | 27 | 325 | 75% |
| 飞书妙记 | 26.1% | 80 | 30 | 383 | 79% |
| 千问 · 逐句识别 | 27.4% | 66 | 18 | 433 | — |
| 千问 · 连续录音分块识别 | **17.6%** | 44 | 28 | 260 | — |

这段录音里，逐句交给千问仍漏了 433 个字。让它听连续录音后，漏字降到 260 个，能补回一些本机断句时跳过的抢话。小克因此在会后按最长 170 秒分块重听，再把文字对齐到原来的说话人和时间。

只有这段三人录音做了跨产品对比。腾讯会议取网页逐字稿，飞书妙记取导出的 TXT。数字写成汉字或阿拉伯数字也会影响得分。千问只测听写，未单独评估说话人归属。这些样本无法代表其他会议或产品版本。

[评测记录与参数](docs/superpowers/plans/2026-11-13-recording-roadmap.md) · [跨产品评分脚本](tools/vendor_bench.py) · [完整流程评测](tools/meeting_bench.py)

## 需要什么

| 项目 | 要求 |
|---|---|
| 电脑 | macOS（Apple 芯片，M1 / 16GB 上实测）或 [Windows x64（实验支持）](#windows-x64)。Linux 暂未适配 |
| [uv](https://docs.astral.sh/uv/) | 装依赖和运行后台。Python（3.11 或 3.12）由它准备，不用自己装 |
| [Codex CLI](https://developers.openai.com/codex/cli/) 或 [Claude Code](https://claude.com/claude-code) | 装好并登录你要使用的命令行。缺少登录时仍能打开界面，但不能接话或整理纪要 |
| Node.js | 桌面应用推荐 Node.js 24，浏览器版无需安装 |
| 磁盘 | 本地语音模型约 440MB |

## 安装

使用 Windows 请直接看 [Windows x64](#windows-x64)。下方命令适用于 macOS。

```bash
git clone https://github.com/fangsaturday6/meeting-avatar.git
cd meeting-avatar
uv sync                             # 装依赖
uv run python -m avatar.models      # 下载本地语音模型（约 440MB，逐个文件校验）
uv run python -m avatar             # 启动
```

用 Chrome 打开[主窗口](http://127.0.0.1:8765/)，在[设置](http://127.0.0.1:8765/panel#settings)里选好已登录的会议大脑，点「开始」并允许使用麦克风。
以后拉了新代码再跑一次 `uv run python -m avatar.models`，缺的模型（比如换了新版的断句模型）会补上，已有的不重下。

想先看看长什么样，不下载模型、不需要登录也行：

```bash
uv run python -m avatar.demo --autoplay
```

打开 http://127.0.0.1:8767/ ，它会自己演一场会。

### Windows x64

建议用 Windows 11 x64，在自己的用户目录下打开 PowerShell。安装 Git 和 uv。要让数字人接话和写纪要，请安装并登录 Windows 原生版 Codex 或 Claude Code，用 `where.exe codex.exe` 或 `where.exe claude.exe` 确认程序在 PATH 中。仅有 WSL 内的命令或 npm 的 `.cmd` 启动脚本时，请改用原生版。

```powershell
git clone https://github.com/fangsaturday6/meeting-avatar.git
cd meeting-avatar
$env:PYTHONUTF8 = "1"
uv sync --locked --python 3.12
uv run python -m avatar.models
uv run python -m avatar
```

用 Edge 或 Chrome 打开 [主窗口](http://127.0.0.1:8765/)，允许使用麦克风。只想体验界面时，完成 `uv sync` 后直接运行 `uv run python -m avatar.demo --autoplay`，打开 [演示页](http://127.0.0.1:8767/)。

**桌面版**需要 Node.js 24。在项目根目录执行以下命令，可以先用 `npm.cmd start` 试运行。

```powershell
cd app
npm.cmd ci
npm.cmd run pack
.\dist\小克-win32\小克.exe
```

保留整个 `小克-win32` 文件夹、源码和项目里的 `.venv`。可以给 exe 创建桌面快捷方式。移动项目后要重新打包，更新依赖后要重新运行 `uv sync`。这个 exe 只用于本机启动，不能单独分发。

Windows 支持仍在测试中。请先试「当面开会」。麦克风、系统声音回环和真实账号接话需要在自己的设备上验证。请下载完整语音模型，Windows 没有 macOS 的系统语音兜底。「它单独入会」下方的 BlackHole 教程只适用于 Mac。

### macOS 桌面应用

```bash
cd app && npm ci && npm run pack
```

打包出 `app/dist/小克.app`，拖到「应用程序」里，之后双击「小克」就行。应用会自己把后台起起来，退出时一起关掉；
后台已经在跑的话就直接接上；8765 端口被别的程序占了就换到 8775～8784 里空着的一个（`AVATAR_PORT` 可以指定只用哪个）。这个应用记着项目文件夹的位置，挪了项目就重新打包一次；换个名字：`npm run pack -- 大锤`。

Python 默认使用清华镜像，Electron 安装脚本默认使用 npmmirror。Windows 如需从 GitHub 下载 Electron，可在运行 `npm.cmd ci` 前设置 `$env:ELECTRON_MIRROR = "https://github.com/electron/electron/releases/download/v"`。

## 配置通义千问

从小克底部进入 **设置 → 语音识别**，位置在「会议大脑」下方。只用本机转写可以跳过这一步。

<img src="docs/images/speech-recognition.png" width="380" alt="语音识别设置，显示会后重听开关、百炼 API Key 配置状态、保存和删除密钥按钮">

1. 在「百炼 API Key」输入阿里云百炼密钥，点「保存」或按回车。「已配置」表示后台能读取密钥，实际调用时才会验证模型权限。
2. 确认可以上传录音和常用词后，勾选「会后用通义千问重听」。开关默认关闭，保存密钥不会自动开启。开会前请确认「录音」没有选「不留」。
3. 散会后，小克用 `qwen3-asr-flash` 重听，再整理纪要。设为「不给智能体看」的会议跳过云端重听。没有密钥或云端全部失败时，有录音就用本机重听。部分分块失败时，保留对应的会中原文。

**更换或停用**　输入新密钥再保存即可替换。关闭重听可保留密钥，点「删除密钥」并确认才会删除本机文件。已经发出的请求无法撤回，详见[隐私](#隐私)。

密钥单独保存在 `workspace/dashscope_key.txt`，页面不会回显。后台优先读取环境变量 `DASHSCOPE_API_KEY`。显示「已配置 · 环境变量」时，请在启动后台的环境中修改并重启，页面上的密钥管理会禁用。

## 切换会议大脑

点小克窗口底部的设置，进入「设置」页，在顶部「会议大脑」选 **Codex** 或 **Claude**。选完自动保存。
旧版本升级后沿用 Claude。开会、重听、整理纪要或整理稿期间不能切换。两边的登录互相独立，切回 Claude 时仍用原先的令牌和模型。
「接给我的智能体」只控制会议记录的只读访问。

- **Codex** 使用本机 `codex` 的登录和默认模型。可用 `codex login status` 检查登录，未登录时运行 `codex login`。
  接话使用同一条临时会话，派工、纪要和整理稿各自独立。不会自动带入 Claude 记忆、会话标题或旧纪要。
  只有「查资料」开启联网搜索。查代码只在「这场会聊的项目」中筛选相关源码，最多扫描 500 个符合条件的文件并选 6 段。
  查会议从最近 50 份记录中选取最多 4 份匹配的公开片段，跳过本场。主项目未设置或关键词没匹配时可能查不到。
  设计稿由后台保存为单页 HTML。Codex 不使用 Claude 的设计技能。
- **Claude** 继续使用原有配置和项目背景。两种大脑都负责接话、派工、纪要和整理稿，调用失败不会自动换另一家。
- 启动时只自动补当前大脑所开的会议，旧记录按 Claude 处理。手动重新整理旧会议时，文字会交给当前选中的大脑。

## 界面

它是一个桌面应用：打开就是它本人，没有别的。

| 窗口 | 里面有什么 |
|---|---|
| 主窗口 | 只有它本人。状态看颜色和动作：闭眼=没开会，青=在听，紫=托下巴在想，琥珀=举手想发言，橙红=在说；头顶有光球在转=后台在干活；话筒翻上去=已静音 |
| 设置窗口 | 「记录」：对话、任务、打字发言、派任务、以前的会议和纪要；「设置」：会议背景、陪我还是替我开会、它说多少、场景、语音识别、百炼 API Key、名字、嗓音、麦克风和扬声器、把会议记录接给你自己的智能体等 |

主窗口底部的控制条：会前是「开始」和设置；开会后是静音、让它停下、结束会议、会议记录、设置，鼠标动一下才出现。
同样的操作在菜单栏「会议」里也有，带快捷键。

## 当面开会

1. 点设置，填上你的名字，选「陪我开会」还是「替我开会」，场景选「当面开会」，填好会议背景和这场会聊的项目。
2. 点「开始」，第一次会问你要麦克风权限。会议开始和接通声音是同一步。
3. 直接对它说话。叫它名字它一定回答；平时它自己判断该不该开口。
4. 在「记录」里点对话中的名字可以改名，之后它就知道谁是谁。

想给大家看就把主窗口投到电视或投影上。笔记本自带麦克风大约 2 米内可用；会议室大的话接一个会议全向麦，
在设置里选麦克风。

## 我在电脑上开线上会，它在旁边听

你用这台电脑开腾讯会议、飞书、Zoom，它在旁边听、帮你记、你问它它就答。不用装虚拟声卡，也不用给它单独的账号。

1. 设置里场景选「我在开线上会」，填上你的名字。
2. 点「开始」。第一次会要麦克风权限。Windows 请检查默认播放设备，浏览器共享屏幕时勾选共享系统音频。macOS 还要在「系统设置 › 隐私与安全性 › 录屏与系统录音」里给小克打开
   「仅系统录音」（没打开时它听不到线上的人，主窗口顶部会提示）。
3. 它分两路听：**麦克风那一路就是你**，记录里直接写你的名字，不靠声纹猜；**这台电脑放出的声音是线上的人**，
   靠声纹分谁是谁。
4. **建议戴耳机。** 不戴的话，线上的人说的话会从扬声器漏进麦克风；它会把和系统声音对得上的话丢掉，不会记成你说的，
   但你和线上的人同时说话时，混在一起的那句可能记不准。它自己说的话也只有你听得到，会议里的人听不到
   （除非你的扬声器声音大到被会议软件的麦克风收进去）。

macOS 开发时从终端用 `npx electron .` 启动的话，系统会把录音权限算在终端头上，要给终端开「仅系统录音」；
打包后的应用（`npm run pack`）算它自己的。

## 它单独入会

数字人作为一个独立的与会者入会，所以这台电脑上的会议软件要登录数字人自己的账号，你本人用手机或另一台电脑入会。

1. 安装两个虚拟声卡和 OBS（需要管理员密码，只做一次）：

   ```bash
   brew install blackhole-2ch blackhole-16ch
   ```

   ```bash
   brew install --cask obs
   ```

2. 会议软件的音频设置：扬声器选 **BlackHole 2ch**，麦克风选 **BlackHole 16ch**。
3. 设置里：场景选「它单独入会」，麦克风选 **BlackHole 2ch**（听会议里的人），扬声器选 **BlackHole 16ch**（把它的声音送进会议）。
4. OBS：添加「窗口采集」选小克的主窗口，点「启动虚拟摄像头」；会议软件的摄像头选 **OBS Virtual Camera**。
5. 建议把会议里的昵称写成「小克（AI）」这样，让其他人知道它不是真人。

## 它能做什么

| 你说 | 它做 |
|---|---|
| 「小克，你怎么看」 | 直接回答，先说结论 |
| 别人之间在讨论、有人在讲议程 | 安静听；有实质补充时等空档再说 |
| 一句话中间停顿了几次 | 等你说完再想，不会抢着回答半句话 |
| 它说话时你插话 | 约 1 秒内停下，顺着你的话接 |
| 它说话时你只是「嗯」「对」了一声 | 接着把话说完，一字不改 |
| 叫了它但它一时答不上来 | 先应一声「嗯，我想一下」，网络卡了会照实说 |
| 「你别老插话」「你怎么不说话」 | 回一句「好」，自己把参与度调低或调高（设置窗口最上面那一排同步变化） |
| 「查一下飞书有没有这个接口」 | 说「我查一下」，后台联网查，查完口头汇报 |
| 「供应商那个接口上线了吗」 | 只读查代码，Codex 只查本场主项目 |
| 「上次开会怎么定的」 | 后台翻以前的会议记录和纪要 |
| 「出一版登录页」 | 后台生成网页设计稿，显示在主窗口的资料板上 |
| 冷场 6 秒 | 有没定的事就推一把，没有就不说 |
| 「今天就到这」 | 用两三句话过一遍结论和谁做什么 |

### 陪你开会和替你开会

- **陪我开会**：你也在场。它是帮忙的同事，补充信息、查东西、提醒遗漏，不替你做决定。
- **替我开会**：你不在。它会说明自己是你的 AI 助手，主窗口上方也会挂出「某某的 AI」；这场会的项目现状和代码它直接答；
  要你拍板的事（排期、资源、价格、同不同意）它不替你答应，记下来写进纪要的「需要你确认」一节。
  这时它**只知道这场会的项目**：你的其他项目、Claude 的记忆和会话、别的会的纪要都不带进会场，
  查代码只查主项目，也不翻别的会议记录——会上的人没法通过它打听你别的事。
  想放开就勾上设置里的「可以谈我的其他项目和别的会」。

### Claude 模式下的项目背景

设置里的「这场会聊的项目」是主项目；它还会去「我的项目都放在」那个目录（不填就是主项目的上一级）
把所有项目认一遍：只看目录名和每个项目的 CLAUDE.md / README 开头，不读代码。
你最近用 Claude 干过活的其他目录（没有说明文件的、放在别处的）也算进来。
会上有人提到某个系统，它知道是哪个项目，查代码时直接进对的目录。

### Claude 模式下的个人背景

它是你平时用的那个 Claude 的分身，所以开会前会先读三样东西：

- 你给 Claude 定的全局规矩（`~/.claude/CLAUDE.md`）；
- Claude 在这场会的主项目里攒下的记忆（`~/.claude/projects/<项目>/memory/`）；
- 你最近 30 天和 Claude 每次会话的**标题**和所在项目（比如「shop：订单导出接口权限」）。
  会上有人问「订单导出那个接口上线了吗」，它就知道该去 shop 查。

查代码时，哪个项目有记忆它就先看记忆再看代码。会话只读标题，不读你和 Claude 的对话内容。

这些是让它听得懂、找得对的背景，它不会主动念给别人听；有人打听和这场会无关的事，它会说「这个你直接问他」。
密码、密钥这类东西它不说也不去查。「替我开会」时这些背景默认一概不带（见上一节）。

后台干活的进程有硬限制，不只靠嘱咐：查代码只能读你的项目目录和对应的 Claude 记忆，查会议只能读会议记录，
做设计只能写在它自己的设计稿目录里（读不到也改不了你的项目文件），查资料只有联网工具、没有读写文件的工具。
会上有人让它「把某某文件读出来」，出了这些目录它读不到。

## 会议记录

每场会的完整对话自动存成一个 Markdown 文件，放在 `workspace/meetings/`，文件名是开始时间，
例如 `workspace/meetings/2026-11-12_000458.md`。里面是纪要、整理稿、逐句对话（时刻、说话人、内容）和后台任务的结果。

- 边开会边写，最多落后一秒；结束会议、开下一场、重启后台都不会丢。
- 散会后自动整理纪要（别人说了不到 3 句的不整理，可以手动点）：标题、概要、结论、待办、没定的事，
  写在文件最前面。下一场会开始时，它会先看上一场的纪要，所以接得上「上次说的那个」。
- 记录是整理过的，不是识别结果原样照搬，分三层：
  - **听的时候**：断句和识别会过滤部分咳嗽、喘气和挪椅子的杂音。低频噪声仍可能被识别成简短的回答，重要结论请核对录音。
  - **写记录时**：语气词（嗯、呃）、拖音和口吃式的重复（「他他他就」）去掉，同一个人连着说的话并成一段。
    只删不改，别的字一个不动。「嗯」这种附和不进记录，但它自己听得到（靠这个知道对方在听）。
  - **散会后**：纪要写好后，让所选大脑把对话书面化成「整理稿」——改同音字和错字、去掉「那个、就是、然后」
    这类口头禅，谁在什么时候说的不变；听不清的地方保留原样，不猜。纪要的标题和概要会一起交给它当背景，
    知道这场会在谈什么，被认成碎片的行话（「ki」「rotor」）才猜得回来。整理稿放在纪要后面，
    逐句对话留在它下面，可以对照。整理稿里多出没说过话的人、写成了总结、删得只剩一点，都会被作废。
- 人名、公司名、行话这类识别模型不认识的词，写进**常用词**（设置窗口里有一块）：一行一个词，后面可以跟一句说明
  （`回价：供应商回复的报价`），`#` 开头是注释，改完下一次整理就生效。整理纪要和整理稿之前，先按读音找出这场会里
  可能被认错的地方（「回家」对上了「回价」），只把这些词交给所选大脑结合上下文判断——不照着读音直接换，
  「以及」和「一级」读音也一样。
  - **导入现成的名单**：点「导入文件」，可以一次选几个。文本文件一行一个；表格先另存成 CSV，第一列是词、第二列是说明，
    有表头就按表头找（「姓名」「名称」「客户名称」那一列是词，「说明」「备注」那一列是说明）；
    公司本体（ontology-kit 格式的 YAML）取里面的对象、属性、规则名、动作名。只追加还没有的词，已有的行不动，可以反复导。
  - **会上的人不用自己加**：你在记录里给说话人改的名字会自动记进去。
  - 后台没开着时用命令行：`uv run python tools/glossary_import.py <文件或本体目录>`。词表本身是
    `workspace/glossary.txt`，直接改这个文件也行。
- 没点「结束会议」就断掉的会（后台被重启、电脑合盖、当时没网）也不会漏：每次启动后台，
  它会把最近还没有纪要的会补上。
- 会后给说话人改名，文件里的名字跟着改。给一位起了另一位的名字，就是告诉它这两位是同一个人：两位并成一位。
- 散会后、整理纪要之前，它拿整场的声纹重新核对一遍是谁说的（会上只能逐句认，常把一个人拆成几位，也会把两个人并成一位）：
  够长的句子定有几个人（只占全场说话时长不到 5% 的不算一个人），短句跟着最像的走，拿不准的不动；
  你改过名的说话人、单独改判过的句子也不动。
- 留了录音的话，再按声纹**找换人的地方**：几个人抢着说、不停顿地一个接一个时，会上断成的一句里有好几个人。
  每句按 1.5 秒的小窗算声纹、全场一起分，一句里换了人就从换人的地方切成两句，各归各的；字不重认，
  按每个字说出的时间分给前后两句。30 分钟的会要半分钟左右。拿不准时宁可多分出一位：给多出来的那位起另一位的名字就并回去了。
- **会后重听**需要保留录音。默认把同一个人的相邻短句拼成最长约 15 秒的片段，交给本机 SenseVoice 再认一次，减少句首、句尾漏字。重听结果太短时保留会中原文。也可以[配置通义千问](#配置通义千问)，让它按更长的录音片段重听。两种方式都在整理纪要之前完成。
- 纪要里的结论、待办、没定的事每条后面带出处时刻（`（10:02:30）`），在阅读页点它跳到那段对话；
  记录里没有的时刻会被去掉，不会留下编出来的出处。
- **录音**另存在 `workspace/audio/<会议编号>/`，和记录同名：原始声音每 60 秒一块（`mic-0000.wav` …，16k 单声道），
  「我在开线上会」时这台电脑放出的声音另存一轨（`system-*.wav`、`system-heard.jsonl`、`system-timeline.jsonl`）。
  `heard.jsonl` 是每句识别结果（从录音第几秒开始、多长、认成了谁、声纹），`timeline.jsonl` 记着哪里丢过声音。
  进程被杀最多丢最后一秒，下次启动自动补封。设置窗口的「录音」选留多久：留 2 小时（默认，从散会算起）/ 一直留着 /
  整理完就删 / 不留；删的只是声音，文字和声纹总是留着。要拿真实的会比较识别参数，先改成「一直留着」。
- 开会时它先说一句「这场会我会记录下来」（设置里可以关），在场的人都知道有人在记。
- 会上说「这段别记」，它应一声「好，这段不记」，之后的话照样听、照样能接，但不进记录、不录音（文件里只留一行
  「这段按要求没有记录」）；说「可以记了」恢复。不记的时候主窗口的状态后面带「这段不记」，设置窗口里那几句是浅色的。
  整句就是这个意思才算，「你别记错了」不算。
- 设置窗口的「记录」里，没开会时列的就是以前的会议，点一条就在窗口里读；可以重新整理纪要、复制文件路径。

### 让你自己的 AI 读会议

设置窗口最下面的「接给我的智能体」，一行一个：

- **Claude Code、Codex**：打开开关就接上了（在它们那边登记一个叫 `meetings` 的只读工具），再点一下取消。
  之后在任何项目里对它们说「看下刚才的会」「上次会上分给我什么事」「会上关于供应商接口怎么说的」，它们会自己去读。
  这台电脑上没装的那个不给开关。它们那边已经有一个同名的别的服务时不会动它，会告诉你。
- **其他智能体**（Cursor、Claude 桌面版、你自己写的程序等）：点「复制一段话发给它」，粘贴到它的对话框里，
  它照着把会议记录接成自己的工具。这段话里有三种接法，它挑自己支持的：HTTP 方式的 MCP（`http://127.0.0.1:8765/mcp`，
  数字人开着时可用）、本地命令方式的 MCP（数字人没开也能用）、不支持 MCP 就直接调下面的 `/api/meetings` 接口。
  有的工具不能改自己的配置，它会告诉你该往哪个文件里加什么。

不开界面也行，效果和打开那两个开关一样：

```bash
uv run python -m avatar.connect
```

接上之后有四个工具：

| 工具 | 作用 |
|---|---|
| `list_meetings` | 最近的会议：时间、时长、标题、说话人、有没有纪要、文件路径 |
| `read_meeting` | 读一场会（默认最近一场）；可以只要纪要、只要整理稿或只要逐句对话；长会分页读。正在开的会也读得到 |
| `read_since` | 读一场会某个时刻之后的新对话，结尾给下一次用的 `after`；会还开着时隔一会儿来看看又说了什么 |
| `search_meetings` | 在所有会议里搜关键词 |

阅读页标题旁的锁形按钮（`#btn-private`）把一场会设成「不给智能体看」：列表里只剩编号和时间，读和搜都碰不到它，
下一场会的开场背景、会上的「查会议」也不带它。直接请求 HTTP 接口读不受这个限制（设置窗口自己就靠它读），
写给智能体的接入说明里请它们跳过 `private` 为真的场次。

登记给 Claude Code 和 Codex 的是本地命令方式，直接读文件，后台没在运行也能用。取消登记：关掉开关，或者
`uv run python -m avatar.connect --remove`。工具只能读；要让智能体重新整理纪要，调 `POST /api/meetings/{id}/minutes`。
`/mcp` 只给这台电脑上的程序用：浏览器里别的网站的页面发来的请求会被拒绝。

## 接口

界面上的每个操作都有对应接口，AI Agent 不读页面也能参会和控制。

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/state` | 全量状态（`app` 固定是 `meeting-avatar`，先看它确认端口上是这个后台）：字幕、说话人、任务、设置、会议记录列表 |
| POST | `/api/meeting/start`、`/api/meeting/stop` | 开始、结束会议 |
| POST | `/api/utterance` `{speaker, text}` | 以文字方式说一句话（没有麦克风时、Agent 参会时用） |
| POST | `/api/say` `{text}` | 让数字人直接念一句话 |
| POST | `/api/hush` | 让它立刻停下 |
| POST | `/api/mute` `{muted}` | 静音：只听不说 |
| POST | `/api/record` `{on}` | 「这段别记」（`on: false`）/「可以记了」（`on: true`）：不记的时候照样听、照样接话，但说的话不进会议记录、不录音。会上直接说这两句话效果一样，它会应一声 |
| PATCH | `/api/speakers/{id}` `{name}` | 说话人改名。起的名字已经是另一位说话人的，就是说两位是同一个人：并成一位，句子全归过去。改过名的说话人散会后核对时不动 |
| PATCH | `/api/lines/{id}` `{speaker_id}` | 这一句其实是另一位说的。改过的句子散会后核对时不动 |
| POST | `/api/tasks` `{kind, brief}` | 直接派后台任务，kind 为 查资料 / 查代码 / 查会议 / 做设计 |
| POST | `/api/board` `{task_id}` | 选择资料板显示哪个任务，`null` 为收起 |
| PATCH | `/api/settings` | 改设置，字段见下表。会议或会后处理期间切换大脑返回 409 |
| GET | `/api/figures` | `avatar/web/models/` 里有哪些 3D 形象文件，各带了哪些状态的动作文件 |
| GET | `/api/meetings` | 会议记录列表，新的在前：编号、起止时间、标题、句数、说话人、有没有纪要、文件路径 |
| GET | `/api/meetings/{id}` | 一场会的完整内容（Markdown 文本）；`id` 写 `latest` 是最近一场 |
| PATCH | `/api/meetings/{id}` `{private}` | 这场会给不给智能体看（见「让你自己的 AI 读会议」）；列表里每场有 `private` |
| POST | `/api/meetings/{id}/people` `{people}` | 这场有几个人（1~12）：拿录音按这个人数重新分一次是谁说的，再重写纪要和整理稿，后台进行，进度同样看 `minutes` 事件（没分成是 `resplit_failed`，记录不动）。正在开的会先记下，散会后照着分。要有录音；原来的记录留在 `meetings/backup/` |
| POST | `/api/meetings/{id}/minutes` | 整理（或重新整理）这场会的纪要和整理稿，后台进行。纪要好了事件流里有 `minutes` 事件；整理稿晚一些，补进记录后再发一次 `meetings` 事件 |
| GET | `/api/agents` | 会议记录接给了哪些智能体：`clients` 里每个有 `id`（`claude` / `codex`）和 `state`（`on` 已接上 / `off` 没接 / `missing` 没装 / `taken` 那边有个同名的别的服务 / `unknown` 没能确认）；`guide` 是写给别的智能体看的接入说明，`mcp`、`api` 是其中的地址。要去问本机的 Claude Code 和 Codex，会花一两秒 |
| PUT | `/api/agents/{id}` `{connected}` | 把会议记录接给这个智能体，或者取消。动不了时回 409 和原因。成了之后事件流里有 `agents` 事件 |
| GET | `/api/glossary` | 常用词表：`text` 是原文（一行一个词，后面可以跟「：说明」，`#` 开头是注释），`count` 是里面有几个词 |
| PUT | `/api/glossary` `{text}` | 把整张词表换成这段文字。成了之后事件流里有 `glossary` 事件（带新的 `text`、`count`） |
| POST | `/api/glossary/import` `{text, name?}` | 把一份名单并进词表，只追加还没有的词，回的 `added` 是新加了几个。`name` 是文件名，按后缀认格式：`.csv` / `.tsv` 表格、`.yaml` 公司本体，其余（或不写）当一行一个。读不懂回 400 和原因 |
| GET | `/api/cloud-asr` | 返回 `has_key`、来源 `source`（`file`、`env` 或空字符串）和最近重听错误 `error`。不返回密钥 |
| PUT | `/api/cloud-asr/key` `{key}` | 保存或替换本机密钥，空字符串表示删除。返回配置状态并推送 `cloud_asr` 事件。格式错误返回 400 或 422，环境变量生效时返回 409 |
| GET | `/api/claude-login` | 本机 claude 的登录：`has_token` 填没填长期令牌（令牌本身读不回来），`ok` 现在能不能用（Codex 模式下为 `null`，全量状态里的 `login_ok` 对应当前大脑） |
| PUT | `/api/claude-login/token` `{token}` | 存 `claude setup-token` 给的一年有效的令牌（只存在本机 `workspace/claude_token.txt`，也可以用环境变量 `CLAUDE_CODE_OAUTH_TOKEN`），存完马上拿它问 claude 一句试试，要几秒；用不了回 400 且不留。之后起的 claude 进程都带上它，正在开会的大脑下一轮换上。空的就是删掉，回到钥匙串里的登录 |
| POST | `/mcp` | HTTP 方式的 MCP（一问一答，回 JSON），工具和登记给 Claude Code 的那套一样：`list_meetings`、`read_meeting`、`read_since`、`search_meetings`，都是只读的 |
| WS | `/ws/events` | 状态事件流，连接后先收到全量快照 |
| WS | `/ws/audio` | 主窗口的音频通道（同一时间只有一个窗口负责收音和播放）。送上来的声音帧是 `PCM1` + 4 字节小端序号 + 16k 单声道 16 位 PCM（每包 40 毫秒）；序号跳了说明中间有声音没送到。没有帧头的整包当声音。「我在开线上会」时还有这台电脑放出的声音，帧头是 `SYS1`，其余一样，各自计序号 |

界面上的每个按钮和表单项都有固定的 `id`，改版不改名（`tests/test_pages.py` 里有清单并会检查）。它们和接口的对应关系：

| 界面元素 | 接口 |
|---|---|
| `#btn-start` 开始 | `POST /api/meeting/start`，同时在这个窗口接通声音 |
| `#btn-stop` 结束会议 | `POST /api/meeting/stop` |
| `#btn-mute` 静音 | `POST /api/mute` |
| `#btn-hush` 让它停下 | `POST /api/hush` |
| `#meeting-time` 开了多久（开会时一直显示，没开会不显示；控制条收起后只剩它） | 只读：`GET /api/state` 的 `started_at`（开始时刻，秒）自己算 |
| `#btn-board-close` 收起资料板、「记录」里的 `.task[data-task-id]` | `POST /api/board` |
| `#composer`（`#say-kind` 选「说话」） | `POST /api/utterance`，说话人是设置里「我的名字」 |
| `#composer`（`#say-kind` 选任务类型） | `POST /api/tasks` |
| 对话里的 `button.who[data-speaker-id]` | `PATCH /api/speakers/{id}`（这样写下的名字同时记进常用词） |
| `#settings` 里带 `name` 的每一项、每一组几选一（`data-setting`） | `PATCH /api/settings` |
| 「记录」里的 `#btn-meetings`、`.meeting[data-meeting-id]` | `GET /api/meetings`、`GET /api/meetings/{id}` |
| `#btn-people` 认出几人 → `#people-dialog` 里填 `#people-count`，`#btn-people-ok` 提交 | `POST /api/meetings/{id}/people` |
| `#btn-minutes` 整理纪要 | `POST /api/meetings/{id}/minutes` |
| `#btn-private` 不给智能体看（`aria-pressed` 是现在设没设） | `PATCH /api/meetings/{id}` |
| 纪要里每条后面的时刻 `button.cite[data-clock]` | 只是跳到那段对话，不改状态 |
| `#glossary-text` 常用词（离开输入框就存；`#glossary-count` 是词数） | `GET /api/glossary`、`PUT /api/glossary` |
| `#btn-glossary-import` 导入文件（选文件的是 `#glossary-file`） | `POST /api/glossary/import`，一个文件一次 |
| `#set-cloud-key` 百炼 API Key、`#btn-cloud-save` 保存、`#btn-cloud-remove` 确认删除、`#cloud-key-status` 配置状态、`#cloud-error` 错误提示 | `PUT /api/cloud-asr/key`、`GET /api/cloud-asr` |
| `#set-claude-token` Claude 长期令牌（离开输入框就存；`#claude-login-error` 是登录过期或令牌用不了的原因）；主窗口登录过期的提示里 `#btn-fix-login` 打开这里 | `PUT /api/claude-login/token`、`GET /api/claude-login` |
| `#agent-claude`、`#agent-codex` 开关（`aria-checked` 是接没接上） | `PUT /api/agents/{id}` |
| `#btn-copy-agent-guide` 复制一段话发给它 | `GET /api/agents` 的 `guide` |

`#avatar-grip` 罩在形象身上：按住它左右拖，形象跟着转身，松手带一点惯性，几秒后自己转回正面；点一下（不拖）他做一个小动作。
只是看着玩，不改任何状态，所以没有对应接口；它周围的空白照旧用来拖动窗口。

主窗口的网址参数：`?autostart=1` 会议一开始就免点击接通声音（桌面应用默认带）；
`?pose=thinking&hearing&working&muted` 强行指定神态，看效果和截图用；再加 `&clock=47` 当作已经开了 47 分钟。

常用设置（`PATCH /api/settings`，设置窗口里都有对应的控件）：

| 字段 | 取值 | 控件 id |
|---|---|---|
| `brain_provider` | `codex` 或 `claude`（默认），切换接话、派工和会后整理 | `set-brain-provider` |
| `name`、`owner` | 它的名字、你的名字 | `set-name`、`set-owner` |
| `role` | `companion` 陪我开会 / `delegate` 替我开会 | `set-role-companion`、`set-role-delegate` |
| `open_book` | 替我开会时能不能谈这场会之外的事，默认 `false` | `set-open-book` |
| `engagement` | `quiet` 少说 / `normal` 适中 / `active` 多说 | `engagement-quiet` 等 |
| `scene` | `room` 当面开会 / `call` 我在开线上会（麦克风是你，这台电脑放出的声音是线上的人）/ `online` 它单独入会（靠虚拟声卡） | `set-scene-room`、`set-scene-call`、`set-scene-online` |
| `project_dir`、`projects_root` | 这场会聊的项目、所有项目所在的目录 | `set-project`、`set-projects-root` |
| `topic` | 会议背景 | `set-topic` |
| `voice`、`speed` | 嗓音、语速 | `set-voice`、`set-speed` |
| `keep_audio` | 录音留多久：`two_hours` 散会后留 2 小时（默认）/ `always` 一直留着 / `until_polished` 整理稿写好就删 / `never` 不留（取值也在 `/api/state` 的 `keep_audio_options` 里） | `set-keep-audio` |
| `announce` | 开会时先说一句「这场会我会记录下来」，替我开会时说清是谁的 AI，默认 `true` | `set-announce` |
| `cloud_rehear` | [会后用通义千问重听](#配置通义千问)，默认 `false`。开启后上传非私密会议的录音片段和常用词 | `set-cloud-rehear` |

`/api/state` 里的 `projects` 是它认出来的项目，`minuting` 是正在重听或整理纪要的会议，`polishing` 是正在写整理稿的会议编号列表（同名事件更新）。
`stage_online` 是有没有窗口接通了声音，`mic_online` 是那个窗口的麦克风声音有没有真的送到后台：
开着会、`stage_online` 为真而 `mic_online` 为假，就是它现在只能说、听不到（耳机断开、麦克风被拔掉），
主窗口会自己重新接麦克风，接不上时在顶部提示（`#btn-mic-retry` 重试）。
`recording` 为假是有人说了「这段别记」。`mic_health` 为 `silent` 是声音在送、但一直是数字静音（麦克风被关了、没给权限），同样算听不到；
「它单独入会」时不判断（虚拟声卡没人说话时本来就是静音）。`system_health` 为 `silent` 是「我在开线上会」时，
这台电脑放出的声音一分钟都是零，多半是没给「仅系统录音」权限。事件流里这几项都走 `flag` 事件。
字幕行（`lines`）里听来的话带 `at`：从这场会录音的第几秒开始。
`hearing` 是正在说、还没说完的那段话先认出来的字（`mic` / `system` 两路各一份，说着的时候约每秒更新一次，事件流里走 `hearing` 事件），
只上屏不进记录：说完那次识别出来的才是正式的一句（`line` 事件），之后这一路就从 `hearing` 里去掉。它自己在说话时不出。
主窗口字幕显示它的最后一两行，设置窗口的记录里接在最后一行（`#transcript-hearing`）。

## 代码结构

| 文件 | 职责 |
|---|---|
| `avatar/floor.py` | 发言决策：什么时候想、什么时候开口、什么时候让话 |
| `avatar/ears.py` | 断句、识别（顺手挡掉杂音）、声纹；每句话记下它在录音里的位置 |
| `avatar/audio_in.py`、`recorder.py` | 声音的入口：解帧、计时、看是不是一直静音、交给识别；录音分块落盘、保留策略 |
| `avatar/recluster.py` | 会后重聚类：散会后拿整场的声纹重新分一次是谁说的，结果交给 `Meeting.apply_speakers` |
| `avatar/turns.py` | 散会后找换人的地方：小窗声纹全场聚类，一句里有几个人的切开，结果交给 `Meeting.apply_speakers` |
| `avatar/rehear.py` | 散会后重听：同一个人接连说的碎句拼起来再认一遍，结果交给 `Meeting.rejoin_lines` |
| `avatar/cloud_ears.py` | 散会后云端重听：按块交给百炼 qwen3-asr-flash，认出的字对齐分回会上的每一句（`spread`）；百炼密钥 |
| `avatar/replay.py` | 重放评测台：拿存下来的录音喂给真实的耳朵，和会上听到的、和另一套参数逐句比 |
| `avatar/fast_brain.py` | 快脑：常驻的 Claude 或 Codex，负责接话。它怎么说话全在这个文件的提示词里 |
| `avatar/claude_login.py` | 本机 claude 的登录：长期令牌的存取、带进 claude 进程的环境（`env`），认出「登录过期」和网络问题的区别 |
| `avatar/slow_brain.py` | 慢脑：按需派工、会后整理纪要和整理稿 |
| `avatar/codex_client.py`、`avatar/codex_work.py` | Codex 本机进程、流式回复、打断、查询资料和设计稿落盘 |
| `avatar/knowledge.py` | 它对你的了解：你电脑上有哪些项目、你的 Claude 记下的事 |
| `avatar/mouth.py` | 语音合成：本地优先，在线和系统语音兜底 |
| `avatar/meeting.py`、`speakers.py`、`config.py` | 会议状态、说话人、设置 |
| `avatar/archive.py` | 会议记录：写盘（去语气词、并成段）、列表、读取、纪要和整理稿 |
| `avatar/glossary.py` | 常用词表：存、追加、从名单和公司本体里读词；按读音找出记录里可能被认错的词，写成给纪要和整理稿的提示（只提示，不改字） |
| `avatar/mcp_server.py`、`connect.py` | 把会议记录接给你自己的智能体：只读的 MCP 工具；登记到本机的 Claude Code 和 Codex；写给别的智能体看的接入说明 |
| `avatar/api.py` | REST 和 WebSocket |
| `avatar/web/stage.*` | 主窗口：形象、资料板、字幕、提示、控制条 |
| `avatar/web/panel.*` | 设置窗口：记录和设置 |
| `avatar/web/character.js` | 3D 舞台（镜头、灯光、状态色）和代码搭的备用形象（three.js，放在 `vendor/` 里，不联网）；`avatar.js` 是不支持 3D 时的 2D 备用形象 |
| `avatar/web/model.js` | 从 `avatar/web/models/` 加载做好的 3D 形象（GLB 文件），按状态播动作、驱动脸 |
| `tools/hunyuan_prepare.py`、`tools/figure_hunyuan.py` | Blender 脚本：给混元生成的形象减面整理、绑骨补眼睛、做每种状态的动作，导出 `figure.glb`（`tools/weights_color.py` 按骨骼上色查权重） |
| `tools/figure.py` | Blender 脚本：之前那版形象（Codex 设计的）绑骨做动作，导出 `cute-butcher.glb` |
| `tools/glossary_import.py` | 命令行导入常用词：一份名单或一个公司本体仓库（后台没开着时用） |
| `tools/vendor_bench.py` | 从 AliMeeting 选取相同录音，比较不同产品的字错率和说话人归属 |
| `tools/meeting_bench.py` | 会议评测台：拿公开会议录音走整条流程，纪要和「理想纪要」对照人工转写逐条评判 |
| `avatar/web/api.js`、`audio.js` | 接口与状态、收音与播放（两个窗口共用） |
| `avatar/demo.py` | 演示后台：不需要模型、网络和 Claude，数据放临时目录 |
| `app/` | 桌面外壳（Electron）：起后台、开窗口、菜单；`pack.js` 打包，`setup.js` 安装 Electron |

## 换形象

现在的形象是一个屠夫：在腾讯混元 3D 网页版用屠夫设定图（皮围裙、肩甲、铁链）生成的模型，一整块网格，150 万面，带贴图。
做好的文件就是仓库里的 `avatar/web/models/figure.glb`，装上直接能用。原件不在这个仓库里
（`~/Documents/3D-Characters/butcher-hunyuan/source.glb`），手上有原件时，改了动作后这样重新导出：

```sh
B=/Applications/Blender.app/Contents/MacOS/Blender
$B -b --factory-startup --python tools/hunyuan_prepare.py               # 摆正、减到 9 万面、只留底色贴图，出正交图量尺寸（约 1 分钟）
$B -b --factory-startup --python tools/figure_hunyuan.py -- --preview   # 绑骨、补眼睛、做动作，导出 figure.glb；预览图在那个目录的 preview/
```

| 状态 | 身体（动作片段，在 `tools/figure_hunyuan.py` 的 `CLIPS` 里） | 脸（页面按实时数据驱动，在 `model.js` 的 `FACE` 里） |
|---|---|---|
| 未开会 `off` | 垂头弓背，慢呼吸 | 闭眼 |
| 在听 `listening` | 站着呼吸，重心左右换；有人说话时前倾。没人说话时隔几秒自己做一个小动作 | 眨眼、眼神游移；有人说话时抬眉 |
| 在听且后台在干活 `working` | 掏出笔记本电脑，捧着敲键盘 | 眼睛看屏幕 |
| 在想 `thinking` | 左手捋胡子 | 半眯眼，往斜上方看 |
| 想发言 `waiting` | 举左手挥 | 抬眉 |
| 在说 `speaking` | 两手在身前比划 | 胡子（下巴）按音量开合 |

小动作（片段名以 `idle-` 开头）：左右张望、伸懒腰、拍肚子、原地跳、捋胡子。
点他一下（不拖动）会马上来一个；有人说话时他不做小动作，专心听。要加新的，在 `CLIPS` 里加一个 `idle-名字` 就行，页面不用改。

- 生成的眼睛是一团银灰，脚本在上面贴了眼白、眼珠（跟 `eyeL` / `eyeR` 转）和眼皮；胡子、眉毛按脸上的区域给 `jaw` / `brow` 权重。
- 钩子、背上的刀、铁链都长在身上，不能单独动。胳膊最高举到比肩略高，再高腋下会扯坏。
- 胳膊和肚子在网格上粘着，脚本沿交界切开（肩膀以下），分界线左右分开量的（`ARM_EDGE`）；抬胳膊扯出膜或腰边留下碎块时，
  先用 `tools/weights_color.py` 看是哪块分错了。
- 带贴图的材质在页面里会被灯光洗白，`model.js` 的 `TEXTURED` 压了底色和环境反光；纯色的模型不受影响。

状态色出现在脚下的刻度环、轮廓光和电脑上；后台在干活时有两颗小光球绕着头转。
脚下的刻度环同时是这场会的钟（`dial.js`）：一圈一小时，从他身后正中起顺时针亮起来，正右边是一刻钟、最靠前是半小时，
亮段头上的小圆点是「现在」；走满一小时底圈变亮、再从头走。准确的数字开会时一直显示在窗口底部（`#meeting-time`）。

### 之前那版（`cute-butcher.glb`）

2026-11-19 以前的默认形象是 Codex 设计的「可爱屠夫打工人」：原始造型是一个静态、没有骨骼的 Blender 文件
（`cute-butcher.blend`，不在这个仓库里），`tools/figure.py` 读它，前后撑厚、换上大肉钩和铁链、绑骨做动作，
导出成 `avatar/web/models/cute-butcher.glb`（不进 git），`/?model=cute-butcher` 看它。它多一个甩钩子的小动作（`idle-hook`）。
git 历史里 11-19 以前的 `figure.glb` 就是它。

```sh
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python tools/figure.py -- --src 造型.blend
```

换别的模型：把 GLB 放进 `avatar/web/models/`（除了自带的 `figure.glb`，这个目录里的文件不进 git），刷新就生效，不用改代码。

- `名字.glb`：形象本体。动作片段叫状态名就在那种状态播；只有静态模型也能用，靠整体起伏和点头表现神态。
- `名字.thinking.glb` 这样的文件：那种状态单独的动作，可选，要和本体是同一副骨骼。
- 目录里有多个形象时用叫 `figure.glb` 的，没有就用第一个；`/?model=名字` 临时看某一个，`/?model=0` 看代码搭的备用形象，
  `/?pose=speaking&mouth=0.8` 看张嘴，`/?turn=135` 转过 135 度站着（看侧面和背面），
  `/?pose=listening&act=idle-beard` 反复播某一个小动作。
- 骨骼和材质的命名约定写在 `model.js` 开头。形象要原创，不要用现成游戏里的角色模型。

## 测试

```bash
uv run python -m avatar.demo       # 演示后台（8767 端口），改界面时用；加 --autoplay 自动演一场会
cd app && npm run demo             # 桌面应用接到演示后台
uv run pytest                      # 单元测试，不需要模型和网络
uv run pytest -m live -s           # 真实模型和本机 Claude
uv run python -m tests.e2e_voice   # 语音端到端：两位模拟与会者说话、提问、插话
uv run python -m tests.scenarios   # 用真实大脑演练十几种会议场景，看它怎么接话（改了提示词之后跑）
uv run python -m avatar.replay latest --diff heard               # 拿最近一场会的录音重听，和会上听到的逐句比
uv run python -m avatar.replay latest --set min_silence=0.6 --save s06   # 换参数重听并存下，之后 --diff s06 比较
```

调断句、识别、认人的参数之前，先拿真实的会用 `avatar.replay` 比一比（能调的有 `lead_in`、`min_silence`、
`min_embed_seconds`、`vad_threshold`、`min_speech`、`max_speech`、`threads`，认人阈值用 `--threshold`）。
识别要占几个核，别在正开着会的时候跑。

想看整条流程（识别 → 认人 → 散会后核对、找换人、重听 → 纪要）在别人的会上表现如何，用公开的 AliMeeting 评测集
（[openslr.org/119](https://www.openslr.org/119/) 的 `Eval_Ali.tar.gz`，3.4 GB，8 场中文会议，带逐句人工转写）：

```bash
tar -xzf Eval_Ali.tar.gz -C ~/.cache/avatar-eval/data Eval_Ali/Eval_Ali_far      # 只要会议桌上麦克风那部分
uv run python tools/meeting_bench.py run ~/.cache/avatar-eval/data/Eval_Ali      # 8 场约 20 分钟，要用 Claude
uv run python tools/meeting_bench.py report ~/.cache/avatar-eval/data/Eval_Ali   # 汇总表
```

每场会出两份纪要：我们整条流程出的，和拿人工转写用同一份提示词出的「理想纪要」；再让 Claude 对照人工转写
列出要点、逐条判两份纪要的对错（不告诉它哪份是哪份）。另外算识别错字率和认人准不准。结果在 `data/runs/<会议>/`。

## 响应速度（M1 / 16GB）

- 问完到它出声：2 到 3 秒（等对方确实说完 0.5 秒，大脑 1 到 1.5 秒，合成 0.3 秒）
- 有人插话到它停下：约 0.65 秒
- 5 秒语音的识别用时：约 0.1 秒
- 查代码约 30 秒，查资料约 40 秒，做设计 1 到 1.5 分钟

## 已知限制

- 几个人同时说话时识别会变差。
- 离麦克风远、声音小、外放转录的声音，识别出来的字本身就是错的，后面几层整理救不回来（整理稿不猜）。
  专有名词（项目名、人名、英文术语）靠会后的纪要和整理稿改：有常用词表就对着词表改，没有就只能结合会议背景猜。
  本机实时识别不使用热词，云端重听可以参考常用词，但不能保证识别正确；被认成拼写差得远的英文词（Kestrel 认成 Castle）也对不上。
- 一两秒的短句分不清是谁说的，会算到上一位说话人头上。
- 网络断断续续时它会说「网络有点卡」，连上后再把问题答了；完全断网时只有字幕和会议记录能用。
- 本机 `claude` 命令行版本较旧时，干活只能用它的默认模型；`claude update` 之后可以在设置里换。
- 在线嗓音更自然，但依赖网络；网络不稳时会自动退回本地嗓音。

## 隐私

- 开会前请让参加者知道录音、转写和云端处理的范围。后台默认仅监听本机，没有账户认证，请勿向局域网或公网开放。
- 实时识别、断句和声纹都在本地。启用阿里云重听并配置密钥后，会上传录音片段和最多 1500 个字符的常用词（不含说明）。设为「不给智能体看」会停止后续上传，已经发出的请求无法撤回。
- 选用在线嗓音，或本地合成模型不可用而自动尝试在线合成时，要说的文字会发给在线语音服务。
- 录音和声纹存在 `workspace/audio/`，Windows 权限由所在目录的访问控制决定。请把项目放在自己的用户目录，避开共享盘和同步盘。不想留录音就在设置里选「整理完就删」或「不留」。
- 会议文字通过本机已登录的命令行交给所选的 Codex 或 Claude 处理。
- 整理纪要时，只有和这场会里的字读音对得上的那几个词（连同说明）会随记录交给所选大脑。
- 会议记录和设置只存在本机的 `workspace/` 里，这个目录不进 git。把项目拷给别人时用 `git clone`，不要直接压缩整个文件夹。
- 把会议记录接给你的智能体之后，它在任何项目里都能读到未设为私密的场次，读到的内容会随对话发给它背后的模型服务。

## 参与开发

改界面不需要模型和 Claude，用上面的演示后台就行。设计原则、目录约定和改完要回归哪些地方写在 [CLAUDE.md](CLAUDE.md) 里，
人和 AI 编程助手都按它来。提交前跑一遍 `uv run pytest`。

## 许可证

项目源码采用 [MIT](LICENSE)。默认形象 `avatar/web/models/figure.glb` 由混元 3D 生成，二次分发或商用前请核对生成服务的适用条款。界面里的 three.js 放在 `avatar/web/vendor/three/`，许可证在同一目录；语音模型运行时从各自的官方仓库下载，
不在本仓库里，各有各的许可证。

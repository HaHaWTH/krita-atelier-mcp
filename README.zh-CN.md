# Krita Atelier MCP™

让 [Krita](https://krita.org/) 亲自替你画一张分层插画。只要接上一个 [MCP](https://zh.minecraft.wiki/w/%E8%BE%85%E5%8A%A9%E7%A8%8B%E5%BA%8F%E4%B8%8E%E7%BC%96%E8%BE%91%E5%99%A8/Mod_Coder_Pack?variant=zh-cn) 客户端，你的[特工](https://zh.wikipedia.org/wiki/%E9%97%B4%E8%B0%8D)就能直接在画布上落笔、截一张 PNG 回去自己欣赏一下画得有多丑、挑一小块区域反复修补，最后吐出一个还能二次编辑的 `.kra` 源文件——妈妈再也不用担心我对着[溜溜梅](https://zh.wikipedia.org/wiki/%E5%A4%A7%E5%9E%8B%E8%AF%AD%E8%A8%80%E6%A8%A1%E5%9E%8B)生图抽出来的死图发呆

![Beacon, a striped lighthouse on a headland at sunset, painted by the included example](docs/media/beacon.png)

> 示例工程 **[Beacon](examples/beacon.ts)**：15 轮录制、低至 483 条德罗尔指令搓出来的结果。天空是可编辑的渐变，大海、岬角、大豪斯和灯光各自在不同图层组里，结构清晰得令人[蒙古](https://zh.wikipedia.org/wiki/%E8%92%99%E5%8F%A4%E5%9B%BD)。

## 这玩意儿能干什么

- **直接操。！你装好的笔刷预设：** 往画布里塞压感曲线、剪影填充、收尖笔触和命名调色板，顺便支持局部放大检查、单图层隔离，或者一键水平翻转预览让你在 1 [普朗克时间](https://zh.wikipedia.org/zh-hans/%E6%99%AE%E6%9C%97%E5%85%8B%E6%99%82%E9%96%93)内发现自己画歪了。
- **玩图层：** 建试验副本、套阴影剪贴、加透明蒙版，关掉重开 `.kra` 也能继续调变换和[滤镜](https://zh.wikipedia.org/zh-cn/%E8%BF%87%E6%BB%A4%E5%99%A8)
- **先打草稿再动笔，告别[大脑](https://zh.wikipedia.org/zh-hans/%E5%A4%A7%E8%84%91)宕机人体：** 对齐参考图比对、标关节和手部接触点、核对透视，并在单独图层里画结构辅助线。
- **全过程留档，方便你事后青蒜特工：** 录制指定批次、一键撤销整批操作，还能导出一个自带可选参考图的单文件 HTML 查看器。

具体用法自己去看 [工具指南](docs/tools.md)、[人体绘制指南](docs/figures.md) 或者 [特工技能文档](skills/krita-atelier/SKILL.md)，笔者懒得在这复读。

## 在[窗户系统](https://zh.wikipedia.org/wiki/Microsoft_Windows)上安装

目前已在窗户系统上的 **Krita 5.3.5**（包含[便携版](https://zh.wikipedia.org/wiki/%E4%BE%BF%E6%90%BA%E8%BD%AF%E4%BB%B6)）和带 npm 的 **Node.js 24** 上验证通过。请确保你用的 Krita 构建版自带 Python 插件管理器和 PyQt5，别拿个[阉割](https://zh.wikipedia.org/zh-cn/%E9%96%B9%E5%89%B2)版跑来问为什么加载失败

1. 把本仓库克隆下来或者把源码 ZIP 解压到一个你有写入权限、而且打算长期留着别手欠删掉的目录里。先启动一次 Krita，然后把它关掉
2. 在项目目录里打开 PowerShell，运行安装脚本：

```powershell
.\setup.cmd
```

如果你用的是藏在偏僻角落里的便携版 Krita，把包含 `bin` 目录的那个文件夹路径传进去：

```powershell
.\setup.cmd --krita "<portable Krita folder>"
```

3. 启动 Krita，然后跑一遍 `npm.cmd run doctor`，用你的艾斯看看运行中的插件版本和检测到的笔刷预设数量正不正常
4. 照着下面那张表配好你的客户端，新开一个会话调用 `studio_state`。如果连上了但还没开画布，它会返回 `current: null`

> 别怕，这安装脚本没有那么反人类

安装器会先给你预览将要改哪些东西，再装锁好版本的 Node 依赖、把 Python 插件科比过去、在 Krita 里启用对应条目，最后贴心地把客户端配置直接打在屏幕上。服务端直接从当前检出目录运行，不用额外折腾。手动安装、自定义配置档、升级和彻底卸载滚去看 [安装与排障指南](docs/setup.md)

## 接入你的[特工](https://zh.wikipedia.org/wiki/%E9%97%B4%E8%B0%8D)

在项目目录里执行对应命令，每一条都会根据你当前机器的 Node 路径和服务端入口吐出一份现成配置，自己把对应片段合并进客户端设置里就行

| 客户端 | 生成配置命令 | 塞到哪去 |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | `node src/config.ts codex` | 把生成的 `[mcp_servers.krita_atelier]` 整段贴进 `config.toml` |
| [Claude Code](https://code.claude.com/docs/en/mcp) | `node src/config.ts` | 拿 `mcpServers` 里的 `krita_atelier` 对象配 `claude mcp add-json`，或者合并进项目 MCP 配置 |
| [Cursor](https://cursor.com/docs/context/mcp) | `node src/config.ts` | 把 `mcpServers` 条目合并进 `mcp.json`（凡是认这种格式的客户端同理） |

附赠一个可选的 [Krita Atelier 技能](skills/krita-atelier/SKILL.md)，专门用来教你的[溜溜梅](https://zh.wikipedia.org/wiki/%E5%A4%A7%E5%9E%8B%E8%AF%AD%E8%A8%80%E6%A8%A1%E5%9E%8B)怎么正经规划构图和自我拷打画作。用 [手抄本](https://developers.openai.com/codex/skills/) 的话，把技能压缩包里或者 `skills` 目录下的 `krita-atelier` 文件夹扔进项目的 `.agents/skills` 里就行。当然你不装技能也无所谓，MCP 已经提供了全部工具

## 精品[溜溜梅](https://zh.wikipedia.org/wiki/%E5%A4%A7%E5%9E%8B%E8%AF%AD%E8%A8%80%E6%A8%A1%E5%9E%8B)推荐

想让特工正经把画画完，至少得满足**能看懂toolcall传回来的图**、**上下文压缩之后不流口水**

纯文本模型或者睁眼瞎多模态就别往里塞了，画出来的东西连它自己都不认识

| 档位 | 模型 | 实测表现 | 建议 |
| --- | --- | --- | --- |
| 精品大果 | `GPT-6.3 Astra`，`Gemini 4 Neon` | 能看懂自己在画什么，指出问题知道怎么改 | 画复杂分层插画、人体和完整场景首选 |
| 人类可用 | `GPT-6 Astra`， `氢/氦基米` | 构图还算人类，偶尔需要手动打断重来 | 简单场景、速涂或者省额度 |
| 构思 | `DeepSeek v4.1 Flash` | 坐标偏移、图层乱叠，看传回来的截图越改越偏 | 可用于观赏迪克在画布上表演行为艺术 |

## 跑一下示例验证没炸

桥接连上之后，按顺序敲这两行命令看它自己动起来呀动起来：

```powershell
npm.cmd run study
npm.cmd run verify:study
```

## 防止特工发疯

默认情况下，文档类工具只能看见通过 Atelier 打开或新建的画布，防止你的特工手感比较好顺手把你画了一周的稿子[回炉重造](https://zh.wikipedia.org/wiki/%E6%AD%BB%E4%BA%A1)。如果你头铁非要让它碰已有的 Krita 文档，安装时自己加上 `--allow-existing`。客户端只能拿到它主动请求的[元](https://www.meta.com/)数据和图片，对外暴露 16 个工具

觉得特工开始画[抽象](https://baike.baidu.com/item/%E7%8B%97%E5%B1%81%E4%B8%8D%E9%80%9A/4316067)东西的时候，去菜单栏 **Tools → Scripts** 底下点 **Atelier** 相关操作就能随时暂停、继续、急停或者撤回整批笔触。注意急停可能会把已经落下去的笔留在画布上，别指望它替你[时光倒流](https://zh.wikipedia.org/zh-cn/%E5%90%89%E8%89%AF%E5%90%89%E5%BD%B1)

默认画作输出目录是 `artwork`，安装记录、配置备份以及请求过的进度帧全都在 `.local` 里。完整绘图指令录制默认关闭，想留案底得你自己手动开启

## 许可证

Krita Atelier MCP 是一个独立项目，采用 **GPL-3.0-only** 许可证开源（很显然不是某[发射台](https://zh.wikipedia.org/wiki/%E5%8F%91%E5%B0%84%E5%8F%B0)那种迫真源码可见授权）。详见 [LICENSE](LICENSE) 与 [第三方声明](NOTICE.md)

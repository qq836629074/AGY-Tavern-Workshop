# 🎨 AGY-Tavern 创意工坊（Official Workshop Registry）

欢迎来到 **AGY-Tavern 官方创意工坊**！这里是专为 [AGY-Tavern](https://github.com/qq836629074/AGY-Tavern) 打造的去中心化精选社区内容库，所有作品均为纯数据 `.agypack.zip` 资源包（零可执行脚本），可在酒馆内 **一键预览、一键安装、无损更新**。

---

## 📦 收录内容分类

| 分类 (`category`) | 说明 |
|---|---|
| `scenario` | 📜 **导演剧本**：完整多幕主线、无限流、悬疑推理、知名 IP 衍生世界线 |
| `character` | 🎭 **精品角色卡**：开箱即用的角色卡（含多开场白、人设、头像与专属世界书） |
| `lorebook` | 📚 **世界书 / 设定集**：修仙境界、赛博世界观、二游百科等可复用的 Lorebook |
| `preset` | ✍️ **文风预设 & 规则包**：轻小说、甜宠 Galgame、悬疑冷峻等对话文风与导演规则 |
| `theme` | 🎨 **主题外观 & 快捷包**：玻璃拟态配色方案、自定义右侧栏 HUD 模板、Quick Replies 快捷胶囊 |

---

## 🚀 创作者 2 步免 Fork 投稿（推荐，10 秒搞定）

**完全不需要 Fork 仓库，也不需要懂 Git 命令！**

1. **在 AGY-Tavern 内一键打包**：
   - 打开酒馆左侧 **「🎨 创意工坊」** → 点击右上角 **「📤 打包投稿作品」**；
   - 按需勾选剧本 / 角色卡 / 世界书 / 预设 / 专属规则（可选上传封面图，未上传会自动使用首个已选角色头像）；
   - 点击 **「📦 生成投稿压缩包」**，得到 `*_workshop_submit.zip`。
2. **拖拽进 GitHub 投稿页并提交**：
   - 点击弹窗内的 **「🚀 立即打开 GitHub 拖拽上传」**（或直接打开 [作品投稿表单](https://github.com/qq836629074/AGY-Tavern-Workshop/issues/new?template=submit_pack.yml)）；
   - 把下载好的 `*_workshop_submit.zip` 直接拖进输入框提交 Issue；
   - 维护者审核并贴上 `approved` 标签后，GitHub Actions 机器人会自动完成安全扫描、更新 `index.json` 并全网上架！

> 💡 **进阶方式（GitHub PR）**：熟悉 Git 的开发者也可以 Fork 本仓库，将 `packs/<pack_id>/` 目录提交 Pull Request，合并后同样自动触发 `index.json` 重建上架。

---

## 🛡️ 社区安全与合规约定

- 官方主仓库仅收录**全年龄优质原创/同人二创**纯数据资源包；
- **严禁上传任何受版权保护的原著小说正文**（`.epub / .docx / .pdf`、`novels/` 目录、单文件超 1.5MB 的 JSON 及超大 `.txt` 均会被 CI 自动拦截）。小说蒸馏剧本请仅打包轻量的分幕骨架、角色卡、世界书与推荐书名提示，玩家安装后可在本地使用 **BYOB（挂载自有原著）** 功能自行绑定原著直读；
- 严禁夹带任何可执行脚本、恶意 HTML/SVG 或侵权商业素材；
- 私人/同好小圈子内容可自行托管一份兼容本格式的 `index.json`，在酒馆创意工坊点击 **「🌐 订阅工坊源」** 即可自由接入。

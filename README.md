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

## 🚀 创作者 3 步投稿指南

1. **在 AGY-Tavern 内一键打包**：
   - 打开酒馆左侧 **「🎨 创意工坊」** → 点击右上角 **「📤 打包投稿」**；
   - 勾选你想分享的剧本 / 角色卡 / 世界书 / 预设，填写作品名、作者署名、分类、简介与标签；
   - 点击导出，获得规范命名的 `<pack_id>.agypack.zip` 与配套的 `meta.json`。
2. **提交 Pull Request 到本仓库**：
   - Fork 本仓库，在 `packs/<pack_id>/` 下放入 `<pack_id>.agypack.zip` 与 `meta.json`（可选配 `cover.jpg` / `cover.png` 封面图）；
   - 发起 PR。GitHub Actions 会自动运行 `python scripts/build_index.py --check-only` 进行安全审计（禁止任何 `.js/.py/.exe/.sh/.html/.svg` 等可执行/脚本文件，禁止路径穿越，检查体积与格式）。
3. **合并即全网自动上架**：
   - 维护者点击 **Merge** 后，CI 自动重新生成根目录的 `index.json` 并推送，所有 AGY-Tavern 玩家的创意工坊立即刷新可见！

---

## 🛡️ 社区安全与合规约定

- 官方主仓库仅收录**全年龄优质原创/同人二创**纯数据资源包；
- **严禁上传任何受版权保护的原著小说正文**（`.epub / .docx / .pdf`、`novels/` 目录及超大 `.txt` 均会被 CI 自动拦截）。小说蒸馏剧本请仅打包轻量的分幕骨架、角色卡、世界书与推荐书名提示，玩家安装后可在本地使用 **BYOB（挂载自有原著）** 功能自行绑定原著直读；
- 严禁夹带任何可执行脚本、恶意 HTML/SVG 或侵权商业素材；
- 私人/同好小圈子内容可自行托管一份兼容本格式的 `index.json`，在酒馆创意工坊点击 **「➕ 订阅工坊源」** 即可自由接入。

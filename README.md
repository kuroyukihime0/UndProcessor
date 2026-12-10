# UndProcessor

专为 **群晖 DSM + Emby** 打造的轻量级 MKV 语言标签修复工具。  
针对媒体库中大量轨道语言被标记为 `und`（未定义）的问题，提供现代 WebUI，结合 **固定规则引擎 + 文本字幕抽样 + OpenAI 兼容接口推理 + 人工审核确认**，底层调用 `mkvpropedit` 实现**毫秒级原位无损修改**，并内置 **PT 硬链接保护** 与 **一键回滚**。

## 核心特性

- **Emby 数据库秒级 Und 检测（只读快照）**：支持配置群晖 Emby 的 `library.db` 路径（可直接以 `:ro` 只读卷挂载），通过临时快照只读查询 `MediaItems` / `MediaStreams2`（零锁库、支持 WAL 增量），1 秒拉取全库音轨或字幕缺失语言标签的 MKV，支持 Emby → 本容器路径前缀映射，并可一键勾选送入分析任务。
- **不抽音频、零重封装、极低资源占用**：容器内仅安装 `mkvtoolnix`（`mkvmerge` / `mkvextract` / `mkvpropedit`），不安装庞大转码套件，完美适配群晖 NAS。
- **双引擎 + 人工审核工作流**：
  1. **固定规则引擎（零 Token）**：支持按 **文件名关键词 / 正则** 一次批量指定多条轨道映射（例如文件名含 `XX组` 时直接设定 `a1=zh`、`s1=zh-Hans`、`s2=zh-Hant`），也支持多条规则自由叠加与按轨道名匹配；自动将 `zh` / `zh-hans` / `zh-hant` 规范化为 `mkvpropedit` 合法的 ISO 639-2 + BCP 47 双代码，内置整片 `a1/a2/s1/s2/s3` 即时测试沙盒。
  2. **文本字幕抽样 + OpenAI 兼容推理**：对未命中固定规则的 SRT / ASS / SSA / WebVTT 字幕自动抽取中间对白片段（自动跳过片头广告并清洗 ASS 特效标签），结合同目录 Emby `.nfo` 线索与自定义补充提示词交由 OpenAI 兼容接口判断（精准区分简繁、双语）。
  3. **音轨谨慎策略**：不识别音频，优先交由固定规则命中；可选允许 AI 仅凭路径/NFO/轨道上下文推测，但默认不自动勾选，强制高亮提醒人工确认。
  4. **先审后改 & Dry-Run**：工作台支持预览字幕采样、一键选用 Emby 常用语言标签（同时写入 `language` 与 BCP 47 `language-ietf` 以及清爽的 Emby 轨道名），执行前可预览每一条完整 `mkvpropedit` 命令。
- **安全保障**：
  - **按 Track UID 精准修改**：使用 `mkvpropedit --edit track:=<UID>`，绝不改错轨道。
  - **PT 保种硬链接检测**：扫描及写入前自动检查 `st_nlink > 1`，默认跳过硬链接避免破坏做种校验；也提供“打破硬链接（先复制独立副本再修改）”高级开关。
  - **快照与一键回滚**：写入前在 SQLite 记录完整原始轨道属性，随时一键回滚。

## 群晖 DSM Docker 部署

### 方式一：直接拉取 GHCR 预构建镜像（推荐）

镜像支持 `linux/amd64`（主流 x86 群晖）与 `linux/arm64`（ARM 群晖），推送 `main` 或打 `v*` Tag 后由 GitHub Actions 自动发布至：

```
ghcr.io/kuroyukihime0/undprocessor:latest
```

> 提示：首次由 GitHub Actions 发布后，如需群晖免登录直接拉取，请到 GitHub 仓库右侧 **Packages → undprocessor → Package settings → Change visibility** 将包设为 **Public**。

1. 在群晖 SSH 中执行 `id` 确认你的 `uid` 和 `gid`（通常为 `1026` 和 `100`）。
2. 复制本仓库的 `docker-compose.yml` 到群晖（例如 `/volume1/docker/undprocessor/docker-compose.yml`），按实际目录修改 `PUID`、`PGID`、媒体库挂载路径（如 `/volume1/video:/media`）以及可选的 Emby 只读挂载（`/volume1/docker/emby/data:/emby-data:ro`）。
3. 在群晖 **Container Manager → 项目 → 新增** 启动，或通过 SSH 执行：

```bash
docker compose pull && docker compose up -d
```

### 方式二：群晖本地源码构建

将仓库克隆到群晖并取消 `docker-compose.yml` 中的 `build: .` 注释，然后执行：

```bash
docker compose up -d --build
```

### 初次使用指引

浏览器访问 `http://<群晖IP>:8080`：
- 进入「系统与接口设置」填写你的 OpenAI 兼容接口 `Base URL`、`API Key` 与 `Model`，点击「测试 API 连通性」。
- （推荐）进入「Emby Und 检测」确认 `library.db` 路径与容器路径映射，一键拉取全库缺失语言标签的 MKV。
- 按需在「固定规则引擎」中添加文件名关键词 → `a1/s1/s2` 映射规则，或在「AI 补充提示词」中维护你的 Emby 整理规则。
- 在「审核与执行工作台」核对提案、Dry-Run 预览命令并执行无损写入。

## Emby 默认语言标签规范

内置的 Emby 预设与快捷选项同时写入 ISO 639-2 (`language`) 和 BCP 47 (`language-ietf`)，兼顾 Emby 新旧客户端识别：

| 常见类型 | `language` | `language-ietf` | 推荐轨道名 |
| :--- | :--- | :--- | :--- |
| 简体中文（字幕） | `chi` | `zh-Hans` | `简体中文` |
| 繁体中文（字幕） | `chi` | `zh-Hant` | `繁体中文` |
| 简英 / 简日双语字幕 | `chi` | `zh-Hans` | `简英双语` / `简日双语` |
| 国语 / 普通话（音轨） | `chi` | `zh-CN` | `国语` |
| 粤语（音轨/字幕） | `yue` | `yue` | `粤语` |
| 日语 / 英语 / 韩语 | `jpn` / `eng` / `kor` | `ja` / `en` / `ko` | `日语` / `英语` / `韩语` |

## 本地开发与测试

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 运行自动化测试
pytest -v

# 启动本地开发服务器
MEDIA_ROOTS=/path/to/your/media DATA_DIR=./data uvicorn app.main:app --reload --port 8080
```

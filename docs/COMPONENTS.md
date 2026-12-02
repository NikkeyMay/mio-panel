# 组件：让澪自己下载能力

仓库里只有代码。模型、服务、插件都由「组件」页按需下载，或者她自己在对话里装。

## 内置组件

| id | 名字 | 装了什么之后 | 大小 |
|---|---|---|---|
| `asr` | 语音识别 | 能听你说话 | 150 MB |
| `tts` | 语音合成 | 能出声 | 300 MB + 模型 2~4 GB |
| `vision` | 视觉 | 能看图 | 约 16 GB |
| `comfy` | 画图 | 能画图 | 1 GB + 模型 |
| `live2d` | Live2D 模型 | 有立绘 | 看你放什么 |
| `plugin_weather` | 示例插件 | 能查天气 | 几 KB |

## 她怎么装

你在对话里说「帮我装语音识别」，她会：

```
1. 调 list_components 看清单和大小
2. 告诉你「要下 150 MB，确定吗」
3. 你说装 → 调 install_component
4. 装完提醒你重启面板
```

安装进度在「组件」页能看到百分比。

## 我自己加一个组件

编辑 `config/components.json`，加一项：

```json
{
  "id": "my_model",
  "name": "我的模型",
  "kind": "download",
  "size": "2 GB",
  "desc": "干什么用的",
  "url": "https://example.com/model.bin",
  "target": "components/my_model/model.bin",
  "check": { "type": "path", "path": "components/my_model/model.bin" }
}
```

支持的 `kind`：

| kind | 字段 | 用途 |
|---|---|---|
| `pip` | `pip: ["包名"]` | 装 Python 包 |
| `git` | `git`, `target` | 克隆仓库 |
| `download` | `url`, `target` | 下单个文件 |
| `zip` | `url`, `target` | 下压缩包并解压 |
| `modelscope` | `repo`, `target` | 从魔搭下模型 |
| `plugin` | `plugin: "weather"` | 生成本地示例插件 |
| `manual` | 无 | 只能手动放，界面只提示 |

`check` 决定「算不算已安装」：

```json
{"type": "path",   "path": "components/xxx"}
{"type": "glob",   "pattern": "models/**/*.model3.json"}
{"type": "module", "name": "faster_whisper"}
{"type": "port",   "port": 8188}
```

## 加插件

插件就是一个 JSON，放在 `assets/plugins/`：

```json
{
  "id": "weather",
  "name": "天气",
  "desc": "查某个城市的天气",
  "kind": "http_get",
  "url": "https://wttr.in/{city}?format=3&lang=zh",
  "params": { "city": { "desc": "城市名", "default": "Beijing" } }
}
```

目前支持 `http_get`：把参数填进 URL，再把返回文本给她。

## 注意

- 仓库不存模型，`.gitignore` 已经把 `assets/models`、`assets/components` 排除了
- 下载走的是各组件的官方源，遵守它们各自的许可
- 大文件建议先确认大小再装（她会问）

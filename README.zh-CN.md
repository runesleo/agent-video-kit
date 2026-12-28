# agent-video-kit 中文 Quickstart

[中文完整文档](./README.zh.md) · [English](./README.md)

## 30 秒生成并检查一份分镜

装好 Node.js 20+、npm 和 Python 3.10+。克隆后在仓库根目录执行最后一行，就能得到一份可编辑的 16:9 讲解项目。生成和预检都在本地完成，无需安装渲染依赖或填写 API key。

```bash
git clone https://github.com/runesleo/agent-video-kit.git
cd agent-video-kit
npm run init -- --template explainer --dir out/lesson && npm run preflight -- out/lesson
```

看到 `Preflight PASS` 后，打开 `out/lesson/script.json` 修改旁白，在同目录的 `motion-storyboard.json` 里调整对应的三个场景。改完再跑 `npm run preflight -- out/lesson`。配音前还要做[分镜检查和独立审核](docs/quickstart.md)。

用 `npm run init -- --list` 查看模板。竖屏短视频选 `shorts`，16:9 柱状图选 `chart`。只生成骨架时可以直接运行 `node scripts/kit-init.mjs --template shorts --dir out/short`。

每期换一个 `--dir`。遇到同名文件时，初始化会停止。只有明确传入 `--force` 才会替换同名脚手架文件，包括项目里的 README。

## 9:16 双语访谈切片

`interview-clip` 自带 20 组中英字幕和 78 秒示例时间轴，暂时没有视频素材也能检查。校验器需要 Remotion 目录中的 TypeScript，首次使用时安装一次依赖。

```bash
npm run init -- --template interview-clip --dir out/interview
npm ci --prefix remotion
node scripts/validate-interview-clip.mjs --config out/interview/clip-config.json --srt out/interview/subtitles-bilingual.srt --strict
```

看到 `PASS · 20 cues` 后，把剪好的素材放进 `out/interview/media/`。按[访谈指南](docs/INTERVIEW_CLIP_QUICKSTART.md)设置 `videoSrc`、时长和字幕。Remotion 读取 JSON 里的 `cues`，改动 SRT 后要同步更新 JSON。预检通过后仍需人工核对翻译、画面和音画同步。

可以在 [GitHub 上点 Star](https://github.com/runesleo/agent-video-kit)，下期从收藏里打开仓库。要让团队复用制作流程，[Leo Labs](https://leolabs.me/workflows?utm_source=github&utm_medium=readme&utm_campaign=agent-video-kit&utm_content=init-zh) 提供内容视频工作流模板和配置示例，也可远程代搭一条流程，用真实任务试跑并交接运行记录。

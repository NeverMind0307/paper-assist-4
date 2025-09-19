PaperAssist — Streamlit 论文修改平台 (示例)
======================================

这是一个示例 Streamlit 应用，用于连接两个微调过的模型帮助学生分步分析并修正论文中的常见错误（19项）。
该打包包含：
- app.py: 主应用
- utils.py: 工具函数（处理上传、调用模型、计算编辑统计）
- presets.json: 模型 URL、提示词与 19 项错误的预设（可修改）
- requirements.txt: 依赖列表
- run.sh: 一键运行脚本

运行方法（在有 Python 环境的机器上）：
1. 创建虚拟环境并安装依赖：
   python -m venv venv
   source venv/bin/activate   # Windows: venv\\Scripts\\activate
   pip install -r requirements.txt

2. 运行 Streamlit:
   streamlit run app.py

配置说明：
- 在 presets.json 中填写 model1 和 model2 的 API URL（以及需要的 headers，若有）。
- prompt1 会加到论文最前面并发送给 model1（负责分步）；
  model1 的输出会随 prompt2 一起发送给 model2（负责错误检测）。
- recheck_template 用于当学生提交修改时对单项错误进行复核调用。

接口约定（你的微调模型需要遵守或适配）：
- 推荐模型 API 接收 POST JSON: { "input": "<text>" } 并返回 JSON 以便平台解析。
- model1 期望返回能表示 steps 的 JSON 或可解析的文本。
- model2 期望返回包含 key \"error_analysis\" 的 JSON，mapping 每个错误名到检测结果。

导出：
- 平台会在会话目录下保存原始论文、模型的请求与响应、每项错误的编辑记录与复核结果，点击“生成并下载压缩包”将下载此会话的所有文件。

注意：此为教学/示例代码，生产部署前请根据安全与隐私要求对文件保存、用户认证与模型调用进行加固。

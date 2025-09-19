import streamlit as st
import json, time, os, uuid, io
from utils import (
    load_presets, call_model_api, extract_text_from_upload,
    save_json, compute_word_level_edit_ops, timestamp, ensure_dir
)

# --- Config & presets ---
BASE_DIR = os.path.dirname(__file__)
PRESET_PATH = os.path.join(BASE_DIR, "presets.json")
presets = load_presets(PRESET_PATH)

# Ensure data dir
DATA_DIR = os.path.join(BASE_DIR, "data")
ensure_dir(DATA_DIR)

st.set_page_config(page_title="PaperAssist — 微调模型论文修改平台", layout="wide")

st.title("PaperAssist — 微调模型论文修改平台")
st.markdown("一个用于教学的论文逐项修改交互平台（Streamlit），支持两阶段模型接入、19项错误检测、按项编辑、计时与导出。")

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
session_id = st.session_state.session_id

# Sidebar: configuration & presets editing
with st.sidebar.expander("预设与模型配置（可编辑并保存）", expanded=False):
    st.subheader("模型 & 提示词")
    model1_url = st.text_input("模型 1 API URL（用于分步）", value=presets["models"]["model1"]["url"])
    model2_url = st.text_input("模型 2 API URL（用于错误检测）", value=presets["models"]["model2"]["url"])
    st.markdown("**第一段提示词（会加在论文最前面，送入模型1）**")
    prompt1 = st.text_area("Prompt 1", value=presets["prompts"]["prompt1"], height=150)
    st.markdown("**第二段提示词（会加在分步结果前，送入模型2）**")
    prompt2 = st.text_area("Prompt 2", value=presets["prompts"]["prompt2"], height=150)

    st.markdown("**十九项错误列表（每行一项）**")
    err_text = "\\n".join(presets["error_list"])
    new_err_text = st.text_area("Error list (19 items)", value=err_text, height=300)
    if st.button("保存预设到 presets.json"):
        new_presets = presets
        new_presets["models"]["model1"]["url"] = model1_url
        new_presets["models"]["model2"]["url"] = model2_url
        new_presets["prompts"]["prompt1"] = prompt1
        new_presets["prompts"]["prompt2"] = prompt2
        new_presets["error_list"] = [line.strip() for line in new_err_text.splitlines() if line.strip()]
        with open(PRESET_PATH, "w", encoding="utf-8") as f:
            json.dump(new_presets, f, ensure_ascii=False, indent=2)
        st.success("已保存 presets.json，刷新页面以加载最新设置。")

st.markdown("---")

# --- Student input and upload ---
st.header("1. 学生信息与论文上传")
with st.form("upload_form", clear_on_submit=False):
    student_name = st.text_input("学生姓名", value="", max_chars=50)
    student_id = st.text_input("学号", value="", max_chars=50)
    uploaded_file = st.file_uploader("上传论文（支持 .txt, .docx）", type=["txt", "docx"], accept_multiple_files=False)
    submit_upload = st.form_submit_button("提交并开始自动分析")

if submit_upload:
    if not uploaded_file:
        st.error("请先上传论文文件。")
        st.stop()
    if not student_name or not student_id:
        st.warning("建议填写学生姓名与学号以便记录。")

    # Prepare working dir for this student/session
    session_id = f"{student_id or 'anon'}_{uuid.uuid4().hex[:8]}"
    session_dir = os.path.join(DATA_DIR, session_id)
    ensure_dir(session_dir)

    # Save uploaded raw file
    raw_path = os.path.join(session_dir, "original_"+uploaded_file.name)
    with open(raw_path, "wb") as f:
        f.write(uploaded_file.getbuffer())

    # Extract text
    paper_text = extract_text_from_upload(uploaded_file)
    save_json(os.path.join(session_dir, "paper_text.json"), {"text": paper_text})

    st.success("论文上传并读取完成，已保存到会话文件夹。")
    st.markdown("开始第一阶段：**模型1（分步）** 解析……")

    # Stage 1: prepend prompt1 and send to model1
    model1_input = prompt1 + "\n\n" + paper_text
    try:
        model1_resp = call_model_api(model1_url, model1_input, presets.get("models").get("model1").get("headers"))
    except Exception as e:
        st.error(f"调用模型1出错：{e}")
        model1_resp = {"error": str(e), "text": ""}

    # Save model1 result
    save_json(os.path.join(session_dir, "model1_raw.json"), {"request": model1_input, "response": model1_resp, "ts": timestamp()})

    # Display model1 output (expected: steps segmentation in a structured or plain text format)
    st.subheader("模型1 分步结果（raw）")
    st.text_area("模型1 输出（只读）", value=str(model1_resp), height=200)

    st.markdown("开始第二阶段：**模型2（错误检测）** 解析……")

    # Stage 2: prepend prompt2 and send model2 (we include model1_resp in the prompt so model2 can use steps)
    model2_input = prompt2 + "\n\nModel1_output:\n" + str(model1_resp) + "\n\nOriginal_paper:\n" + paper_text
    try:
        model2_resp = call_model_api(model2_url, model2_input, presets.get("models").get("model2").get("headers"))
    except Exception as e:
        st.error(f"调用模型2出错：{e}")
        model2_resp = {"error": str(e), "text": ""}

    save_json(os.path.join(session_dir, "model2_raw.json"), {"request": model2_input, "response": model2_resp, "ts": timestamp()})

    st.success("模型2 完成检查，正在生成交互界面……")

    # Parse model2 response into structured detection results.
    # Here we expect model2 to return a JSON-like mapping from error name -> {flag: True/False, instances:[{loc, excerpt}], explanation, suggestion}
    # If model2_resp is not structured, fall back to a single bucket "Model output" for user to inspect.
    try:
        detection = model2_resp if isinstance(model2_resp, dict) else {"raw": str(model2_resp)}
    except Exception:
        detection = {"raw": str(model2_resp)}

    # Save structured detection
    save_json(os.path.join(session_dir, "detection.json"), detection)

    # Store session meta in session_state
    st.session_state["session_dir"] = session_dir
    st.session_state["paper_text"] = paper_text
    st.session_state["detection"] = detection
    st.session_state["model1_resp"] = model1_resp
    st.session_state["model2_resp"] = model2_resp
    st.session_state["student_name"] = student_name
    st.session_state["student_id"] = student_id

# --- Interactive editing area ---
if st.session_state.get("session_dir"):
    session_dir = st.session_state["session_dir"]
    paper_text = st.session_state["paper_text"]
    detection = st.session_state["detection"]
    error_list = presets["error_list"]

    st.header("2. 逐项错误展示与编辑")
    st.markdown("点击每一项错误展开，查看AI定位、解释与修改建议。你可以在页面内直接修改对应片段，并提交AI复核。系统会记录每一项的计时与修改统计。")

    # If detection has structured per-error results, use them. Otherwise create default entries.
    if all(k in detection for k in ["error_analysis","summary"]) :
        per_error = detection["error_analysis"]
    else:
        # create placeholders: for each of 19 errors, give flag False and empty instances
        per_error = {}
        for idx, name in enumerate(error_list):
            per_error[name] = {
                "flag": False,
                "instances": [],
                "explanation": "",
                "suggestion": ""
            }

    # session storage for timers and edits
    if "timers" not in st.session_state:
        st.session_state["timers"] = {}
    if "edits" not in st.session_state:
        st.session_state["edits"] = {}

    # Show each error as expander
    for err_name in error_list:
        item = per_error.get(err_name, {"flag": False, "instances": [], "explanation":"", "suggestion":""})
        label = f"{err_name} — 可能存在" if item.get("flag") else f"{err_name} — 未检测到"
        with st.expander(label, expanded=False):
            st.write("检测到的片段（如果有）:")
            instances = item.get("instances", [])
            if not instances:
                st.info("模型未提供定位片段。你可以手动在文本中查找或直接整体编辑下方文本。")
            else:
                for i, inst in enumerate(instances):
                    st.markdown(f"- 位置描述: {inst.get('loc', '')}")
                    st.markdown(f"  > 文本摘录: {inst.get('excerpt', '')}")

            st.write("模型解释（个性化）:")
            st.write(item.get("explanation") or "（无）")

            st.write("模型修改建议（个性化）:")
            st.write(item.get("suggestion") or "（无）")

            # Editing interface: show the full paper with the relevant excerpt highlighted - for simplicity use a textarea of the whole paper.
            st.markdown("**在下面编辑论文（当前为全文，建议只修改定位片段或与本错误相关的部分）**")
            textarea_key = f"edit_{err_name}"
            if textarea_key not in st.session_state:
                st.session_state[textarea_key] = paper_text
            edited = st.text_area("可编辑论文文本", value=st.session_state[textarea_key], height=300, key=textarea_key)

            cols = st.columns([1,1,1,1])
            if cols[0].button("开始计时", key=f"start_{err_name}"):
                st.session_state["timers"][err_name] = {"start": time.time(), "end": None, "abandoned": False}
                st.success("计时开始")

            if cols[1].button("完成并提交复核", key=f"complete_{err_name}"):
                # stop timer
                t0 = st.session_state["timers"].get(err_name, {}).get("start")
                if t0:
                    st.session_state["timers"][err_name]["end"] = time.time()
                # compute edit ops between original and edited
                ops = compute_word_level_edit_ops(paper_text, edited)
                # save edit record
                rec = {
                    "edited_text": edited,
                    "ops": ops,
                    "ts": timestamp()
                }
                st.session_state["edits"][err_name] = rec
                # save to disk
                save_json(os.path.join(session_dir, f"edit_{err_name}.json"), rec)

                # submit to model2 (recheck only this error) — craft a short prompt
                recheck_prompt = presets["prompts"]["recheck_template"].replace("{{ERROR}}", err_name)
                recheck_input = recheck_prompt + "\n\nEdited_paper:\n" + edited
                try:
                    recheck_resp = call_model_api(model2_url, recheck_input, presets.get("models").get("model2").get("headers"))
                except Exception as e:
                    st.error(f"复核调用失败：{e}")
                    recheck_resp = {"error": str(e)}

                save_json(os.path.join(session_dir, f"recheck_{err_name}.json"), {"request": recheck_input, "response": recheck_resp, "ts": timestamp()})
                st.success("已提交给模型复核，结果已保存。请查看 recheck 文件或页面顶部的记录。")

            if cols[2].button("放弃并记录", key=f"abandon_{err_name}"):
                t0 = st.session_state["timers"].get(err_name, {}).get("start")
                if t0:
                    st.session_state["timers"][err_name]["end"] = time.time()
                    st.session_state["timers"][err_name]["abandoned"] = True
                st.warning("已记录为放弃。")

            if cols[3].button("恢复为原始文本", key=f"reset_{err_name}"):
                st.session_state[textarea_key] = paper_text
                st.experimental_rerun()

            # show current timer and edit summary if exists
            timer = st.session_state["timers"].get(err_name)
            if timer and timer.get("start"):
                elapsed = time.time() - timer["start"]
                if timer.get("end"):
                    elapsed = timer["end"] - timer["start"]
                st.write(f"已用时：{elapsed:.1f} 秒（若放弃已标注）")
            if err_name in st.session_state["edits"]:
                st.write("最近一次编辑记录：")
                st.json(st.session_state["edits"][err_name])

    st.markdown("---")
    st.header("3. 导出与下载")
    st.markdown("完成所有修改后，点击下方按钮生成包含全部记录的压缩包。压缩包内含：原始论文、模型1输出、模型2输出、每项错误的编辑记录、AI-学生交互（raw 请求/响应），以及会话元数据。")

    if st.button("生成并下载压缩包"):
        zipname = os.path.join(session_dir, f"export_{session_id}.zip")
        # create zip of session_dir contents
        with st.spinner("正在打包，请稍候..."):
            import zipfile, glob
            with zipfile.ZipFile(zipname, "w", zipfile.ZIP_DEFLATED) as zf:
                for root, dirs, files in os.walk(session_dir):
                    for fn in files:
                        zf.write(os.path.join(root, fn), arcname=os.path.relpath(os.path.join(root, fn), session_dir))
        st.success("已生成压缩包。")
        with open(zipname, "rb") as f:
            st.download_button("点击下载会话压缩包", data=f, file_name=os.path.basename(zipname))

    st.info(f"会话目录：{session_dir} （服务器端）")
    st.write("如果你想离线查看或二次处理，会话目录中包含所有 JSON/请求/响应与原始文件。")

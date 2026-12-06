# ZXX Drama Studio (`zxxdrama`) Workspace & Interoperability Rules

- **Canonical Studio Root**: `/Users/zhaoxiaoxi/Desktop/AI短剧制作/02_Antigravity制作/ZXX_Drama_Studio/zxx-drama-studio` (note: if the workspace also contains an empty `/Users/zhaoxiaoxi/Desktop/AI短剧制作/zxx-drama-studio` directory, always resolve Studio code, `.venv`, `backend`, and `frontend` under `/Users/zhaoxiaoxi/Desktop/AI短剧制作/02_Antigravity制作/ZXX_Drama_Studio/zxx-drama-studio`).
- **LAN & Local Web Workbench**: `http://zxxdrama.local:8765`, `http://zxxdrama:8765`, or `http://127.0.0.1:8765` (Vite dev: `:5173`).
- **Safety Lock on Paid Video/Image Platforms**: When invoking `zxx_run_skill_automation` or hosted browser automation for Xiaoice (`aigc-api-tool.xiaoice.com`), Higgsfield (`https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm`), or Liblib (`https://www.liblib.tv/`), always default to `dry_run=true` or draft-fill only — never auto-submit paid cloud tasks without explicit user confirmation.
- **Admin RBAC**: Thinking Skills (`思考用到的 Skill`) and Film/Directing Knowledge (`影视相关知识`) are strictly Admin-only (`role == "admin"`).

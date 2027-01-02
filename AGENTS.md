# Hướng dẫn phát triển TikTok OpenReel AI

## Bảo vệ tuyệt đối dữ liệu người dùng (KHÔNG NGOẠI LỆ)

- **TUYỆT ĐỐI CẤM** chạy `shutil.rmtree`, `rm`, `Remove-Item`, `unlink` hoặc bất kỳ lệnh xóa/ghi đè nào lên thư mục dữ liệu thật của người dùng (`projects/`, `03_voice_clone/`, `04_workspace/`, `assets/stickers/`, `active_project.json`) trong test, script kiểm thử, hoặc thao tác tự động.
- Mọi unit/smoke test có đọc/ghi/xóa project, config, giọng mẫu hoặc workspace **BẮT BUỘC** chạy hoàn toàn trong `tempfile.TemporaryDirectory()` kết hợp `mock.patch` (`project_manager.PROJECTS_DIR`, `project_manager.ACTIVE_PROJECT_FILE`, `get_project_root`, `GEMINI_TTS_USAGE_FILE`...).
- **Cấm gọi `get_project_root(fake_id)` rồi xóa thư mục trả về** vì hàm này tự fallback sang `active_project` khi thư mục `fake_id` chưa tồn tại.
- Chỉ được xóa một project trong `projects/` khi chính người dùng yêu cầu **đích danh tên project đó** và xác nhận rõ ràng.

- Trước mọi thay đổi giao diện dashboard, đọc [DESIGN.md](DESIGN.md) và xem thành phần đang chạy có cùng vai trò. Với hộp cài đặt, lấy #auto-pipeline-modal trong scripts/webapp/static/index.html làm mẫu khung mặc định.
- Tái sử dụng cấu trúc, màu chức năng và kiểu điều khiển hiện có. Nếu chủ đích thay mẫu chung, cập nhật DESIGN.md cùng thay đổi và giải thích phạm vi tác động.
- Trước khi bàn giao thay đổi giao diện, đối chiếu với mẫu trên PC và kích thước iPhone. Kiểm tra các trạng thái, thao tác cuộn, bàn phím và Lưu có liên quan. Ghi rõ nếu chỉ kiểm tra trên giả lập.
- Khi yêu cầu chỉ thay đổi UX, kiểm tra phạm vi lưu, dữ liệu gửi vào hàng đợi và hành vi xuất video qua các điểm vào hiện có.

## Ponytail

- Với tác vụ lập trình, ưu tiên thay đổi nhỏ nhất giải quyết trọn yêu cầu và tái sử dụng cấu trúc, thành phần có sẵn. Kiểm tra qua các thao tác người dùng thường dùng và các luồng liên quan, nhất là cấu hình, hàng đợi, dữ liệu đã lưu và xuất video.
- Chỉ kích hoạt Ponytail cho tác vụ lập trình trong repo khi người dùng yêu cầu dùng Ponytail cho tác vụ đó. Dùng `full` nếu người dùng không chỉ định mức. Quy ước này chỉ áp dụng trong phiên phát triển dự án.
- Yêu cầu chỉ “đánh giá” thì đọc và phân tích. Chờ người dùng yêu cầu triển khai trước khi sửa tệp.

## MCP tích hợp

- Khi đổi workflow, preset, cấu hình hoặc quyền mà ChatGPT sử dụng, đối chiếu registry trong scripts/mcp_server/managed.py, catalog.py, schema thực và test_mcp_v2. Chỉ đưa trường công khai vào danh sách cho phép. Giữ kiểm tra quyền ở server và duyệt độc lập cho lệnh ghi.
- Xác minh tools/list theo từng nhóm quyền, máy đích và mã chống trùng. Không dùng dữ liệu render thật để thử lệnh ghi nếu chưa được yêu cầu.

## Đồng bộ ngữ cảnh (Codex ↔ Antigravity)

- Đầu phiên làm việc mới, đọc [PROJECT_STATE.md](PROJECT_STATE.md) để nắm nhanh trạng thái kiến trúc, commit gần nhất, các file cục bộ không được đụng và hạng mục đang theo dõi.
- Sau mỗi đợt triển khai có thay đổi tính năng lớn, kiến trúc hoặc quy trình mới, cập nhật lại [PROJECT_STATE.md](PROJECT_STATE.md) trước khi commit.
- Không tự ý restart server khi đang render và không commit/revert dữ liệu người dùng được liệt kê trong [PROJECT_STATE.md](PROJECT_STATE.md).

## Shift Left (Chốt chặn trước khi commit)

- **Nguyên tắc "1 nhân vật = 1 giọng nói duy nhất" (Voice Identity Lock):**
  - Mỗi nhân vật (`A`/`B`/`C`/`D`) bắt buộc giữ đúng **1 speaker cố định** xuyên suốt toàn bộ video; nghiêm cấm `random.choice()` chọn người đọc mới trên từng câu (như `select_sample()` mặc định của VietVoice-TTS) hoặc đổi engine/giới tính giữa chừng.
  - Mọi preset giọng phải khớp **100% giới tính thật** của speaker gốc (`gender` + `edge_voice` dự phòng + nhãn nhóm UI), không bao giờ gửi chỉ thị `"FEMALE"` vào speaker Nam hoặc ngược lại.
  - Khi thêm/sửa bất kỳ engine hay preset giọng nào, bắt buộc kiểm tra đối chiếu giới tính + khóa cố định speaker tham chiếu trong unit test trước khi bàn giao.
- Khi sửa cấu hình, hàng đợi, retry hoặc pipeline (`app.py`, `longform_vlog.py`, `index.html`), phải kiểm tra trọn vòng đời dữ liệu: **Tạo → `_req_for_project()` → Queue → Thực thi → `lf_meta` → `load-config` → Retry**.
- Không đưa field `list`/`dict`/Pydantic model (như `dialogue_guests`) vào `str_fields`; không dùng `model_copy(update=...)` bỏ qua kiểm tra kiểu cho dữ liệu từ client/hàng đợi cũ.
- Pipeline chạy hàng đợi/retry **không được ghi đè ngược** file cấu hình gốc của project (ví dụ `faces.json`); chỉ lưu khi người dùng chủ động chỉnh trên UI.
- Khi sửa hàm tạo dữ liệu trung gian (như `reaction_library()`, `_BUILTIN_REACTION_SEEDS`, voice config), test **bắt buộc phải chạy tới hàm tiêu thụ cuối** (ví dụ `reaction_library()` → `_context_cues()`), kiểm tra đúng kiểu dữ liệu (`str` CSV vs `list`) và xác nhận mọi file asset tham chiếu đều tồn tại trên đĩa.
- Khi sửa component Remotion (`.tsx`) có cache `.webm`, tăng `ui_v` trong props ở `longform_vlog.py` để vô hiệu hóa cache cũ; đồng thời kiểm tra lại `node --check` cho JS inline nếu chạm `index.html`.
- **Config Parity Contract (Chốt chặn đồng bộ cấu hình UI ↔ Backend):**
  - Mọi trường cấu hình lưu bền vững trong `#auto-pipeline-modal` bắt buộc khai báo duy nhất tại `MODAL_FIELD_REGISTRY` trong `scripts/webapp/static/index.html` (cấm viết tay lặp lại `getElementById` trong `loadLongformClips()` hoặc `saveAutoPipelineDefaults()`, và luôn dùng helper toàn cục `_setModalElVal` / `_setModalElChk` thay vì biến cục bộ `setVal`).
  - Mọi trường mới bắt buộc đồng bộ đồng thời `OneClickPipelineReq`, `PIPELINE_DEFAULT_KEYS` (nếu `saveInDefaults: true`) và `_req_for_project()`.
  - Trước mọi commit chạm modal cấu hình, bắt buộc pass `test_v1192_config_parity_contract` và kiểm tra Playwright thật: **Mở modal → Nạp Project A → Đổi sang Project B rỗng → 0 `ReferenceError`, 0 dính dữ liệu chéo, Lưu project gọi thành công `/api/longform/save`**.
- **Tự Self-Review & Tự Fix trước khi bàn giao (Shift Left):** Trước mỗi lần commit & báo cáo, bắt buộc tự rà lại `git diff` theo góc nhìn phản biện: kiểm tra các điểm cắt chuỗi (`[:N]`), thứ tự ưu tiên tham số, dữ liệu dài nhất (worst-case), và mọi chỗ `mock` có thể che mất hàm tiêu thụ cuối. Nếu phát hiện lỗi tiềm ẩn, **tự vá + chạy lại test luôn** rồi mới commit & báo cáo (không đợi người dùng nhắc *"đánh giá lại"*).
- **Bắt buộc chạy trước mọi commit backend/UI:**
  `.\03_voice_clone\venv\Scripts\python.exe -m unittest scripts/test_pipeline_smoke.py -v`
  (kèm test chuyên biệt của module đã sửa và kiểm tra Playwright `1280×800`, `390×844`, `320×568` nếu chạm `index.html`).

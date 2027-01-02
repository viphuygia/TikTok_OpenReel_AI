# PROJECT_STATE — Tài Liệu Đồng Bộ Ngữ Cảnh (Codex ↔ Antigravity)

## Automated 5-Gate AI Video QA, Config Parity Contract & AE Suite 15 (`v119.0`–`v120.4` · 02/01/2027)

- **`v120.4` (Tự tạo bản xem thử 480p sau hậu kỳ/đổi cảnh, lưu đủ `render_history.json` + `av_audit` & fallback đọc `render_spec.json`):**
  - `_execute_quick_tweak_output()` (`scripts/webapp/app.py`):
    - Thu giữ `sw_render_res` ở cả 3 nhánh hậu kỳ (`audio_only`, `insert_clips`, `swap_segments`) để giữ đủ `av_audit`, `duration_sec`, `audio_mix`; kế thừa đầy đủ metadata từ `_src_hist_meta` / `new_spec` và gọi **`_record_render_history(ws_dir, final_mp4.name, meta)`**.
    - Tự gọi **`_render_auto_480p(p_root, final_mp4)`** sau khi xuất (mặc định bật cho job từ hàng đợi, video gốc có `auto_render_360p` hoặc đã có `_review_480p`); khi `overwrite_original=True` tự xóa bản 480p cũ trước khi nén lại.
  - Thêm helper chỉ-đọc `_fallback_output_meta_from_snapshot()` trong `/api/projects/outputs` để mọi video đã xuất có `render_spec.json` nhưng thiếu `render_history.json` (như `tweak_1798889824_afa8bc79.mp4`) hiển thị ngay đủ nhãn `Clip dài`, Vibe, Giọng, Nhạc, `Nội dung đăng ✓`, `Cấu hình bản xuất ✓`.
  - **Kiểm chứng:** `py_compile` exit `0`; `143/143` `test_pipeline_smoke.py` OK (gồm `test_v1204_*`); vá `p_root / "04_workspace"` thay `ws_dir` ở `api_list_project_outputs()`; server sống `PID 4000` (`:8000`/`:8443`) xác nhận `tweak_1798889824_afa8bc79.mp4` trả đủ `render_meta` và `review_360_status="ready"`.

- **`v120.3` (Zero-Loss Multi-Vibe `swap_segments`, Quản lý Snapshot thông minh, Tiến độ thật từng overlay & Dọn thẻ Active Job):**
  - **Tiến độ thật từng overlay (`scripts/longform_vlog.py`):** thêm `progress_cb` vào `render_vlog_remotion_overlays()` kèm watcher thread daemon gọn trong `_render_remotion_batch()` (tự join sạch ở `finally`) và báo tiến độ fallback `_render_one_immediate`.
  - **Zero-Loss Fallback & Smart Snapshot Retention (`scripts/webapp/app.py`):**
    - Bỏ chặn `HTTP 400` khi thiếu `base_video.mp4` trong `swap_segments`: còn `base_video.mp4` → vá nhanh (*Surgical Splice*); đã dọn vì render nhiều Vibe → tự dựng lại từ `patched_plan` + `02_video_tho/` và **giữ nguyên 100% giọng đọc, phụ đề, cấu hình (0 RPD)**.
    - Thêm `_prune_snapshot_heavy_caches()` (thay rule cắt cứng 3 file cũ): ưu tiên dọn file nặng (`base_video.mp4`, `main_clean.mp4`, `overlays_cache/`) ở **snapshot mồ côi** (không còn MP4 trong `05_output/` hoặc thiếu `plan.json`), sau đó **luôn giữ bản mới nhất cho mỗi cặp `(content_vibe, aspect_ratio)`** cộng thêm các slot mới nhất (mặc định `6`, giữ nguyên toàn bộ JSON/WAV/SRT nhẹ); `_delete_single_output_file()` tự dọn kèm heavy cache của video đã xóa.
    - Thêm `_resume_ov_dir_matches_aspect()` lọc fallback `_render_resume_cache/ov_*` đúng hướng `16:9` / `9:16`.
    - Nối đủ `progress_cb` (`35% → 68%` Remotion, `70% → 94%` FFmpeg), `resource_cb` và cập nhật `current_step=4/5` trong `swap_segments`.
  - **Giao diện (`scripts/webapp/static/index.html`):**
    - Mở khóa nút áp dụng Đổi/Xóa cảnh cho mọi video có `plan.json` (đổi cảnh báo chặn sang ghi chú thông tin dựng lại nền 0 RPD khi `has_base_video=false`).
    - Dọn nhãn thẻ **Active Job** & `resourceLine` khi đang chạy `is_fast_tweak` (hiển thị `✂️ Đổi/Xóa N cảnh · Giữ 100% giọng đọc (0 RPD)` thay vì `🎬 Dài · Mục tiêu 2p` / `AI · Antigravity...`).
  - **Kiểm chứng:** `INLINE_SCRIPTS_OK: 3`; `142/142` `test_pipeline_smoke.py` OK (gồm 2 test mới `test_v1203_*`); vá tràn ngang `320×568` ở `#pipeline-status-text` & tên file dài `break-all`; Playwright 3 viewport (`1280×800`, `390×844`, `320×568`) **`0` lỗi, `0` trùng ID, `0px` tràn ngang**; server sống `PID 33332` (`:8000`/`:8443`). Job `91bb9d56` đã xuất hoàn tất `VLOG_120s_16x9_4K_comedy_1798883975_tweak_1798889824_afa8bc79.mp4` (`663.5 MB`, snapshot kèm `overlays_cache/` 107 file).

- **`v120.2` (Sửa UX hàng đợi Đổi/Xóa cảnh, cắt phụ đề ASS theo giao cắt AE thật & tái dùng cache overlay khi vá cảnh):**
  - **Phụ đề ASS & AE Overlap (`scripts/longform_vlog.py`):**
    - Thêm `_trim_subtitle_interval_against_mute_windows()` và thay kiểm tra điểm giữa (`_mid`) trong `srt_to_ass_file()` bằng phép trừ khoảng thời gian thật (pad `0.06s`, min giữ `0.32s`), dứt điểm lỗi câu thoại lệch mép vẽ đè lên chữ AE toàn màn hình (như `"Công ty tổ chức sát"` ở `00:33.1`).
  - **Tối ưu tốc độ `swap_segments` bằng Overlay Cache (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
    - `_save_longform_render_snapshot()` lưu thêm `overlays_cache/` (NTFS hardlink / fallback `copy2` cho `*.webm`, `*_props.json`) + `overlays_manifest.json` (tự dọn giữ tối đa 3 bản mới nhất cùng `base_video.mp4`).
    - Thêm `filter_reusable_ae_overlays()` và tham số `reuse_ae_overlays`/`invalidated_windows` cho `render_vlog_remotion_overlays()`: khi vá cảnh, tái dùng toàn bộ overlay không AE (cache hit props) và toàn bộ AE overlay không giao cắt với cảnh bị đổi; nếu không có AE overlay nào bị ảnh hưởng thì bỏ qua luôn `extract_subject_popout_assets()`.
    - Lưu snapshot `overlays_cache` **trước** khi dọn `ov_dir_sw` và cập nhật tiến trình trực tiếp (`35%` / `70%`).
  - **Nhãn hàng đợi & Banner sống trên Kho Video (`scripts/webapp/app.py`, `scripts/webapp/static/index.html`):**
    - Thêm `_describe_fast_tweak_payload()` (an toàn thứ tự khởi động module khi `_load_output_render_meta` chưa nạp xong) để `_job_summary()` & `api_quick_tweak_output(enqueue=True)` xuất đầy đủ `is_fast_tweak`, `fast_tweak_mode`, `fast_tweak_output_name`, `fast_tweak_edits_count`, `fast_tweak_overwrite`, `fast_tweak_label` kèm `duration_sec`/`aspect_ratio`/`content_vibe`/`quality_preset` thật từ snapshot video gốc (tự sửa luôn nhãn job cũ `91bb9d56`).
    - Hiển thị badge cyan `✂️ Đổi/Xóa N cảnh` rõ ràng trên Hàng đợi & Nhật ký (`tab10`); bổ sung `#gallery-pending-tweak-banner` và `[data-tweak-status-key]` cập nhật tại chỗ trong `renderPipelineState()` (không làm reset thẻ `<video>` đang phát); `applyOutputStudioSwaps()` cập nhật trạng thái hàng đợi ngay và hiện toast rõ đang chờ xếp hàng hay đang chạy.
  - **Kiểm chứng:** `INLINE_SCRIPTS_OK: 3`; `140/140` `test_pipeline_smoke.py` OK (gồm 3 test mới `test_v1202_*`); Playwright 3 viewport (`1280×800`, `390×844`, `320×568`) **`0` lỗi console/page, `0` trùng ID, `0px` tràn ngang**; server sống (`PID 36560`, `:8000`/`:8443`) nhận diện đúng job chờ `91bb9d56` (`✂️ Đổi/Xóa 1 cảnh · 120s · 16:9`).

- **`v120.1` (Thiết kế lại `ScrapbookTape` & `RippedPaperCutout`, lọc người quay lưng, chặn tiêu đề cụt nghĩa, ẩn badge người nói khi AE toàn khung + Nâng cấp trọn bộ Sticker Studio):**
  - **AE Real-World Polish:**
    - `VlogAeScrapbookTape.tsx` (`ui_v 1→2`) & `VlogAeRippedPaperCutout.tsx` (`ui_v 2→3`): bỏ hẳn mảng giấy trắng/kem đặc che kín 76% cảnh quay — đưa ảnh thật sắc nét **vào trong khung ảnh Polaroid/giấy xé** kèm băng keo Washi và chủ thể nổi 3D.
    - `scripts/ae_motion_fx.py`: siết kiểm tra khuôn mặt nằm trong foreground đã tách (`face_box is not None`, `conf >= 0.72`, `face_to_fg >= 0.022`) để loại cảnh người quay lưng đứng trước camera; mở rộng `_VI_DANGLING_TAIL_WORDS` (thêm `"sát"`, `"tổ"`, `"chức"`...) và thêm `allow_mid_chop=False` ở `_pick_headline_for_time()` để không cắt cụt `"CÔNG TY TỔ CHỨC SÁT"`.
    - `scripts/longform_vlog.py`: tự đưa cửa sổ AE toàn khung vào `speaker_card_blocked` (`"both"`) và lọc `moments` để ẩn `VlogSpeakerBadge` (`Như 3H`) đúng lúc hiệu ứng chạy.
  - **Sticker Studio Upgrade:**
    - `scripts/sticker_studio.py`: nâng trần `20 MP → 120 MP` (kèm `Image.MAX_IMAGE_PIXELS >= 125M`), **cắt `crop_box` trước** rồi tự thu nhỏ `LANCZOS <= 2400px` / `<= 6MP` trước khi gọi IS-Net.
    - `scripts/webapp/app.py`: nâng upload `15 MB → 50 MB`, nới `from-project` lên `24` mục và cache đọc/giải mã HEIC theo `rel_path`.
    - `scripts/webapp/static/index.html`: vá ô chọn Project trắng trơn (`#tab11-proj-select` fallback `/api/projects`); thêm chọn nhiều mặt + 1 chạm **`✂️ Tách tất cả`** chạy tuần tự có tiến độ + dải preview xóa nhanh; thêm chế độ **`✏️ Khoanh tự chọn`** (`touch-action: none`) để cắt người quay lưng, đồ ăn, thú cưng.
  - **Kiểm chứng:** `INLINE_SCRIPTS_OK: 3`, `TSC_EXIT=0`, 4 ảnh PNG thật (`ScrapbookTape` & `RippedPaperCutout` `16:9` & `9:16`), Playwright 3 viewport **`0` lỗi JS, `0` trùng ID, `0px` tràn ngang**, toàn bộ 5 bộ test OK.

- **`v120.0` (AE Suite 15 Cutout · Tổng 26 Composition AE + Gỡ toàn bộ 5 chốt khóa cứng + Kiểm chứng ảnh PNG thật):**
  - **7 mẫu AE cũ nâng chuẩn sáng & responsive:** `VlogAeRippedPaperCutout` (`ui_v 1→2`), `VlogAeNeonCyberHud` (`ui_v 2→3`), `VlogAeVHSRewindFreeze` (`ui_v 1→2`), `VlogAeSplitCutout` (`ui_v 5→6`, bỏ cắt `ellipsis`/`nowrap`), `VlogAeKineticQuote` (`ui_v 2→3`), `VlogAeGlitchWhipTitle` (`ui_v 1→2`), `VlogAeTriptychSlam` (`ui_v 1→2`).
  - **7 mẫu AE Cutout mới (CSS/SVG thuần, siêu nhẹ, sáng trong, orientation-safe & head-safe):**
    `VlogAeComicHalftone`, `VlogAeGlassReceipt`, `VlogAeSpotlightDossier`, `VlogAeCameraViewfinder`, `VlogAeBreakingNews`, `VlogAeScrapbookTape`, `VlogAeCinemaLetterbox` — đã export trong `types.ts` và đăng ký đầy đủ trong `Root.tsx`.
  - **Gỡ 5 chốt khóa cứng:**
    - `scripts/ae_motion_fx.py`: mở khóa `_NO_POPOUT_VIBES = set()`, thêm `ALL_AE_CUTOUT_STYLES` (15 kiểu) + `VIBE_CUTOUT_POOLS` + `select_cutout_styles_for_vibe()` để vibe điện ảnh/hoài niệm (`cinematic_deep`, `retro_nostalgia`, `docu_natgeo`...) chạy nhóm tinh tế, không dính comic/neon.
    - `scripts/longform_vlog.py`: gom `FULLSCREEN_AE_MUTE_PREFIXES` (ẩn phụ đề ASS đúng mili-giây cho đủ 15 cutout + toàn bộ AE toàn màn hình); mở `sticker_density="minimal"` chạy 2 cutout nhẹ + 1 spotlight; nâng trần hợp lý (`normal` ≥90s: 4, `rich/meme` ≥110s: 7); thêm `_record_ae_event()` phủ đủ toàn bộ AE; đổi cắt cứng `[:28]`/`[:42]` ở `GlitchWhipTitle`/`CinematicLowerThird` sang `smart_vi_headline()`; sửa cờ Remotion 4 `bundle --out-dir` để tái dùng 1 bundle/job thay vì fallback re-bundle lặp lại.
    - `scripts/video_qa.py`: nâng trần `MiHu Agent` (`ae_overlay_events[:24]`, `eff_ae_events[:18]`).
  - **Kiểm chứng:** `npx tsc --noEmit` exit `0`; **18 ảnh PNG thật** (`remotion still` ở `16:9` pillarbox & `9:16`) đã soi trực tiếp bằng mắt và tinh chỉnh sạch `GlassReceipt` (tách con dấu `ĐÃ CHỐT!` khỏi `#2026`), `SpotlightDossier`/`NeonCyberHud` (thu gọn nhãn trái), `ScrapbookTape` (tách badge khỏi Washi tape); toàn bộ unit test (`test_v120_*`) chạy sạch.

- **`v119.10` (Vá 4 mục tự kiểm tra từ `v119.8`/`v119.9`):**
  - `scripts/webapp/app.py`:
    - Thêm `_resolve_tweak_photo_cards()` và lưu `photo_cards` / `disable_photo_cards` vào snapshot output; truyền đầy đủ `photo_cards`, `photo_cards_dir` và `sticker_inventory` (kèm `reaction_sticker_files` ở nhánh insert-clip) trong cả `swap_segments` lẫn rebuild hậu kỳ clip chèn.
    - Thêm `style_preset_id` vào `AgyWorkshopPlanReq` / `GeminiWorkshopPlanReq` và chuyển tiếp trực tiếp qua `_build_three_option_planner_prompt()` (cả `brand_brief` & `story_note`), `api_workshop_plan_gemini`, `api_workshop_plan_agy`, `api_workshop_plan_auto` và 2 điểm gọi trong pipeline Video Ngắn.
    - `/api/stickers/upload` nhận thêm `effect: str = Form("wiggle")` và truyền vào `create_diecut_sticker()`.
  - `scripts/webapp/static/index.html`:
    - `uploadTab1Files()` & `startDownload()` tự làm mới `#tab8-raw-list` và danh sách project khi tải vào `02_video_tho`.
    - `applySelectedStylePresetConfig()` áp thêm `title_style`/`subtitle_style`; bổ sung khung sửa inline `#st2-edit-box` + nút `✏️ Sửa` tại Tab 3 (`PUT /api/style/presets/{id}`).
    - Đưa `#tab11-sticker-effect` ra dùng chung cho cả Upload thường lẫn chọn ảnh Project; xóa biến thừa `cbJson`.
    - Tách 3 ID trùng lặp ở Tab 7 sang `tab7-disk-*` (cập nhật đồng thời cả `tab7`/`tab8` trong `loadSystemDiskUsage()`), đạt **0 trùng ID toàn DOM**.
  - **Kiểm chứng:** `INLINE_SCRIPTS_OK: 3`, **`171/171`** unittest OK (`test_v11910_*` + `test_v1192_config_parity_contract`), Playwright 3 viewport (`1280×800`, `390×844`, `320×568`) **`0` lỗi JS, `0` trùng ID, `0px` tràn ngang**, Config Parity modal Project A → B rỗng sạch hoàn toàn.

- **`v119.9` (Gộp `Nguyên Liệu` vào `📁 Project`, Sticker ảnh thật từ Project + tách riêng từng người 1 chạm, nâng cấp `Style DNA v2`):**
  - `scripts/sticker_background.py` & `scripts/sticker_studio.py`: thêm `detect_faces_for_crop()` dùng YuNet cục bộ (`03_voice_clone/model/opencv_face/face_detection_yunet_2023mar.onnx`) xuất khung bán thân chuẩn hóa `[0..1]`; mở rộng `create_diecut_sticker()` nhận `crop_box` (cắt trước khi chạy IS-Net tách nền) và `effect` (lưu ngay vào `sticker_effects.json`).
  - `scripts/style_presets.py` (mới): thư viện đa preset (`assets/style_presets/*.json`), `measure_reference_video_metrics()` đo thật ASL (giây/cảnh), WPS và màu nhấn chủ đạo, `build_style_contact_sheet()` dựng Contact Sheet có timestamp, `format_style_preset_prompt_block()` bơm công thức Hook/mạch truyện/văn phong vào AI Đạo diễn cho cả Video Dài & Ngắn.
  - `scripts/longform_vlog.py` & `scripts/webapp/app.py`:
    - Thêm `GET /api/stickers/project-images`, `POST /api/stickers/detect-faces`, `POST /api/stickers/from-project` (kiểm tra path traversal chặt, tự chuyển HEIC nếu cần).
    - Thêm `GET /api/style/presets`, `POST /api/style/presets/learn`, `PUT/DELETE /api/style/presets/{preset_id}`; vá thông báo lỗi đường dẫn ở `api_style_analyze_agy`.
    - Đồng bộ Config Parity cho `style_preset_id` (`OneClickPipelineReq`, `_req_for_project()`, `saved_lf_cfg`, `generate_longform_chapter_script`, prompt Video Ngắn).
  - `scripts/webapp/static/index.html` & `DESIGN.md`:
    - Gộp `tab1` (`Nguyên Liệu`: Upload iPhone/PC, SMB Share, ngăn gập tải URL + thư mục phụ, thẻ Quét Mặt/Biển Số) vào **`📁 Project` (`tab8`)**; thanh điều hướng còn **7 tab chính** + `⋯ Nâng cao`; `switchTab('tab1') → 'tab8'`; thanh đáy iPhone slot 1 đổi sang `Project`; đồng bộ 2 chiều chọn Project.
    - Nâng cấp `tab11` (`🎭 Sticker`) với `#tab11-proj-picker-wrap` (tích chọn hàng loạt) và khung **`✂️ Tách người`** 1 chạm (`#tab11-face-crop-stage`).
    - Nâng cấp `tab3` (`Style DNA v2`) với thư viện preset + `#auto-style-preset` trong `#auto-pipeline-modal` (đăng ký tại `MODAL_FIELD_REGISTRY`).
  - **Kiểm chứng:** `INLINE_SCRIPTS_OK: 3`, **`167/167`** unittest OK (gồm `test_v1199_*`, `test_v1192_config_parity_contract`, `test_sticker_background`), Playwright 3 viewport (`1280×800`, `390×844`, `320×568`) **`0` lỗi JS, `0px` tràn ngang**.

- **`v119.8` (Tinh gọn thanh Tab hướng Output-Centric, Review lời thoại & cảm xúc dạng text, Phẫu thuật đổi/xóa cảnh giữ nguyên 100% giọng đọc):**
  - `scripts/longform_vlog.py`:
    - Sửa lỗi log cảm xúc ở nhánh Gemini batch (`"emotion": str(g_emo or "neutral")` giữ đúng `throat_clear`/`whisper`/`sigh`); bổ sung `raw_text`, `delivery`, `inline_tags`, `effective_emotion` vào `synthesized_blocks` (batch, per-sentence, teaser) và `_voice_line_records`.
    - Thêm helper thuần `apply_plan_segment_edits()` (Time-Locked Invariant: giữ nguyên 0.00s `duration`/`timeline_start`/`timeline_end`/`chapter_index`; hỗ trợ `swap` có kẹp biên và `delete_fill` theo thứ tự ưu tiên Ripple Extend liền kề → Auto B-roll đa dạng → dịch cửa sổ cùng clip, mặc định `mute_audio=True`).
    - Thêm tham số `patch_segment_indices` cho `render_longform_ffmpeg_vlog()` (Surgical Splice): chỉ cắt/che mặt lại đúng cảnh đã đổi, trích các lát giữ nguyên từ `reuse_base_video_path` đồng bộ codec/fps/audio stream rồi concat và chạy `_audit_av_sync()`; tự tắt mic gốc khi `seg.get("mute_audio")`.
  - `scripts/webapp/app.py`:
    - Đồng bộ Config Parity cho `phonetic_overrides` (`OneClickPipelineReq`, `_req_for_project()`, `saved_lf_cfg`, `voice_settings`, `voice_options`, tách riêng theo project — không đưa vào `PIPELINE_DEFAULT_KEYS`).
    - Mở rộng `/api/files/raw-thumb` nhận `seek_sec` tùy chọn (giữ nguyên MD5 cache tách biệt).
    - Thêm `GET /api/outputs/voice-script` (0 RPD, tương thích ngược video cũ, nâng cấp tag inline sang `effective_emotion`, gắn cờ `fallback_lost_emotion`, xuất `plain_text_export`).
    - Thêm `GET /api/outputs/segments` (ghép lời thoại AI trùng mốc giây & cảnh báo `ae_overlay_events` lên từng cảnh, trả danh sách `raw_clips` không bị loại).
    - Thêm nhánh `tweak_mode="swap_segments"` trong `_execute_quick_tweak_output()` (bảo vệ path traversal qua `_resolve_project_raw_file`, giữ `base_video.mp4` an toàn khi `overwrite_original=True`, tái dùng cache `.webm` Remotion, giữ `narration_coverage` / `voice_engine_counts` / `ae_overlay_events`).
  - `scripts/webapp/static/index.html` & `DESIGN.md`:
    - Tinh gọn thanh nav: đưa `🎬 Kho Video` (`tab6`) lên #2 cạnh `Nguyên Liệu`; gom `tab4`/`tab5`/`tab3` vào dropdown nổi `⋯ Nâng cao` (`#nav-more-menu`) giữ nguyên toàn bộ ID & badge tiến độ; đổi slot 2 thanh đáy iPhone `#pwa-bottom-nav` sang `📜 Nhật ký` (`tab10`).
    - Thêm ô `🗣️ Phiên âm cách đọc riêng` (`#auto-phonetic-overrides`) trong `#auto-pipeline-modal` (đăng ký tại `MODAL_FIELD_REGISTRY`).
    - Thêm **`#output-studio-modal`** (`🎬 Review thoại & Đổi cảnh` — sticky preview + tab `🎙️ Giọng đọc & Cảm xúc` highlight tag/lọc/seek/copy + tab `✂️ Đổi / Xóa cảnh (Giữ 100% giọng)` với clip picker nội tuyến & submit `swap_segments`), gom gọn 9 thao tác phụ trên thẻ Kho Video vào `<details>⚙️ Hậu kỳ, Xuất lại & Quản lý file</details>`.
  - **Kiểm chứng:** `INLINE_SCRIPTS_OK: 3`, **`158/158`** unittest OK (3 test mới `test_v1198_*` + `test_v1192_config_parity_contract`), Playwright 3 viewport (`1280×800`, `390×844`, `320×568`) **`0` lỗi, `0px` tràn ngang**.

- **`v119.7` (Nâng cấp đồng bộ toàn bộ hiệu ứng AE + vá 3 lỗi hình ảnh + giảm `timing_conflict` + đổi tên QA thành `MiHu Agent` `qa_rubric_v3`):**
  - `scripts/ae_motion_fx.py`: thêm `smart_vi_headline()` (giữ trọn từ ghép tiếng Việt như `"NHÂN VIÊN"`/`"CẮT CẢNH"`, cắt theo vế dấu câu, không chặt cụt `"TƯỞNG ĐÂU TOÀN NHÂN"` hay `"ỦA ALO, CẮT"`), `is_truncated_vi_headline()`, và `remap_track_points_for_canvas()` quy đổi tọa độ tracking từ clip dọc `9:16` vào đúng dải pillarbox `16:9` trong `track_face_callout_keyframes()`.
  - Remotion TSX (`VlogStickerOverlay.tsx`, `VlogAeSpotlight.tsx`, `VlogAeMagazineCover.tsx`, `VlogSubjectPopout.tsx`, `VlogAeFilmFreeze.tsx`, `VlogAePolaroidScatter.tsx`, `VlogAeFlashCompare.tsx`, `VlogAeTypoKineticSub.tsx`):
    - `dual_collage` xếp cạnh nhau thoáng (`flex` + `gap`) lộ trọn >94% cả 2 ảnh & 2 caption (hết đè mất ảnh trong).
    - `VlogAeSpotlight` xóa hẳn nền đen `rgba(4,7,15,0.44)`, đổi sang HUD trong suốt + 4 ngoặc tiêu điểm phát sáng.
    - Nâng độ sáng nền trong trẻo cho 5 hiệu ứng Freeze/Compare + co font động cho tiêu đề 5–6 từ; thêm glass backing pill cho `minimal_pop` (`VlogAeTypoKineticSub`).
  - `scripts/longform_vlog.py` & `scripts/narration_coverage.py`: bump `ui_v` mọi component đã sửa để vô hiệu hóa cache `.webm`; thu hẹp sai số câu nói `ae_typo_v2` (`4.0s → 1.4s`) và ưu tiên preset giữa/trên trên `16:9`; ẩn ASS subs khi `ae_mag_cover_`/`ae_popout_`/`ae_film_freeze_` đang chạy; giảm `flexible_budget` (`nonstop`: `_boost=1.02`, `fraction<=0.88`, divisor `2.85`, `eff_budget_wps=4.65`) chống rớt 4 câu chốt mỗi chương; ghi `ae_overlay_events` vào `director_stats`.
  - `scripts/video_qa.py`, `scripts/webapp/app.py`, `scripts/webapp/static/index.html`: đổi tên QA Review Clip thành **`MiHu Agent`**, nâng `QA_RUBRIC_VERSION = "qa_rubric_v3"`, sửa false-positive chê `golden_moments = []`, tự đưa `mid_sec` của các hiệu ứng AE vào `focus_timestamps_sec` của Contact Sheet, thêm 2 kiểm tra tất định Gate 4 (`AE_HEADLINE_TRUNCATED`, `AE_SPOTLIGHT_OFF_SUBJECT`).
  - **Kiểm chứng:** `tsc --noEmit` exit `0`, inline JS `vm.Script` 3/3 OK, Playwright 3 viewport (`1280×800`, `390×844`, `320×568`) **`0` lỗi, `0px` tràn ngang**, toàn bộ 4 bộ unittest OK.

- **`v119.6` (Chặn triệt để lỗi mất danh sách `photo_cards` khi auto-save modal & tự đồng bộ badge ảnh theo project):**
  - `scripts/webapp/app.py`: `api_longform_save()` bỏ qua khóa `photo_cards` (`updates.pop("photo_cards", None)`) — `photo_cards` chỉ do bộ endpoint `/api/projects/{pid}/photo-cards*` quản lý; lúc pipeline ghi `saved_lf_cfg` bảo toàn bản `photo_cards` mới nhất trên đĩa.
  - `scripts/webapp/static/index.html`: loại bỏ `photo_cards` khỏi payload lưu của `saveCurrentProjectConfig()` & `saveProjectCastConfigNow()`; thêm `#wrap-photo-cards` vào danh sách loại trừ của listener `change` auto-save chung; thêm `_syncPhotoCardsState()`, khóa chống race-condition đổi project (`_projectPhotoCardsPid` / `_photoCardsLoadSeq`), và gọi `loadProjectPhotoCards(pid)` ngay trong `loadLongformClips()` để mở modal là thấy đúng số ảnh & danh sách.
  - Đã khôi phục 12 ảnh sáng `02/01 09:48–09:51` (`pc_1798858*.jpg`) vào `projects/2026_yep_opswat/04_workspace/longform_config.json` (không xóa bất kỳ file ảnh nào trên đĩa).
  - `scripts/test_pipeline_smoke.py`: thêm `test_v1196_photo_cards_protected_from_longform_save_and_ui_sync` (**`153/153`** OK, inline JS 3/3 OK, Playwright 3 viewport `0` lỗi / `0px` overflow / `anySaveWithPhotoCards=false`).

- **`v119.4` + `v119.5` (Diệt lỗi "khúc đầu chơi trì", khóa tỷ trọng 1 clip, nâng cấp AI Review `qa_rubric_v2` & chế độ `auto_heal` "Chiêu cuối"):**
  - `scripts/golden_moments.py`: loại `"khen"` khỏi `_SPEECH_RE`, chặn câu mô tả thuần hình ảnh (`"Có cảnh nữ đầm đen xinh..."`) kích hoạt nhầm `Golden Moment` trừ khi có tín hiệu nói/hát/cười/giữ âm gốc; thêm bộ lọc `_is_garbled_transcript()` loại ảo giác Whisper lặp; mở rộng `_VI_STOPWORDS`; giới hạn tối đa 1 Golden Moment trong 25% đầu danh sách clip.
  - `scripts/longform_vlog.py` & `scripts/narration_coverage.py`:
    - Thêm `disable_golden_moments` và `max_clip_share_override` cho `build_longform_timeline_plan()`; khóa trần mỗi clip (`<= 12%` / `<= 14s` / `<= 4` cảnh khi `>= 8` clip) kèm phân bổ bù **2-pass water-filling**; hạ ngưỡng `diverse_shots()` xuống `c_dur >= 45s` (`n_shots >= 3`).
    - Cập nhật `flexible_status(..., eligible_sec=...)` đánh giá trung thực theo dung lượng B-roll thực đạt (giữ nguyên hành vi cũ khi không truyền `eligible_sec`).
    - Thêm `mute_windows` cho `srt_to_ass_file()` ẩn phụ đề ASS dưới khi `VlogAeTypoKineticSub` (`ae_typo_v2_*`) đang hiển thị banner trùng nội dung; nâng nhẹ độ sáng nền mờ pillarbox (`brightness=-0.16:saturation=0.80`).
  - `scripts/video_qa.py`: nâng `QA_RUBRIC_VERSION = "qa_rubric_v2"`; thêm `analyze_plan_pacing_metrics()`; bổ sung luật tất định `SINGLE_CLIP_DOMINANCE` (`WARN >= 18%` / `BLOCK >= 26%` khi `>= 8` nguồn) và `OPENING_DRAG_SILENCE` trong Gate 1; nạp `clip_dominance`, `golden_moments`, `chapter_coverage`, `opening_35s` vào prompt AI Critic kèm 4 tiêu chí chấm lặp góc quay / giữ chân 30–35s đầu / cân bằng 3 hồi / trùng banner; thêm `plan_auto_heal_action()` (tối đa 1 lần, **cấm tuyệt đối** auto-retry khi `rpd_exhausted=True`).
  - `scripts/webapp/app.py` & `scripts/webapp/static/index.html`: thêm `auto_heal` vào `qa_gate_mode` (`OneClickPipelineReq`, `_req_for_project()`, `#auto-qa-gate-mode` giữ nguyên Config Parity Contract); nối 3 điểm Auto-Heal có kiểm soát (Gate 1 pre-TTS ~0đ, Gate 2 non-RPD resynth 1 lần — giữ checkpoint `qa_gate2_blocked=True` khi gặp `429 RPD`, Gate 4/5 post-render lưu điểm Trước → Sau `lf_meta["auto_heal"]`), không ghi đè `longform_config.json` trong lượt tự sửa.
  - **Kiểm chứng:** **`152/152`** tests OK (`test_video_qa`, `test_pipeline_smoke`, `test_face_emoji_mask`, `test_mcp_v2`), inline JS `vm.Script` 3/3 OK, Playwright 3 viewport (`1280×800`, `390×844`, `320×568`) **`0` lỗi, `0px` tràn ngang**.

- **`v119.3` (Xóa triệt để lọt thẻ cảm xúc `[thì thầm]`/`[ngạc nhiên]` trên SRT & Gemini TTS, nén khoảng nghỉ toàn bộ chương chống rớt `timing_conflict`, tự chạy Gate 5 AI Critic sau render):**
  - `scripts/voice_engine.py`: bổ sung đầy đủ thẻ tiếng Việt (`thì thầm`, `ngạc nhiên`, `bất ngờ`, `cười nhẹ`, `cười khẽ`, `cười khúc khích`, `thở dài nhẹ`, `thở hổn hển`, `tằng hắng`, `há hốc`) + lưới quét dự phòng `_RESIDUAL_STAGE_TAG_RE` (bảo toàn `[SFX:...]`); áp dụng `strip_vieneu_emotion_tags()` ngay đầu `synth_gemini_tts_wav()` để Gemini 3.8 không bao giờ đọc thành chữ thẻ ngoặc vuông (cảm xúc đi qua `speechMetadata.style`).
  - `scripts/longform_vlog.py`: nâng cấp thẻ inline (`[thì thầm]`/`[ngạc nhiên]`/`[cười]`/`[thở dài]`/`[hắng giọng]`) lên `sentence_emotion` trước khi strip cho Gemini/TTS; lọc sạch thẻ không hỗ trợ ở VieNeu-TTS; mở rộng retry nén khoảng nghỉ (`_scales = (0.62, 0.35)`, `_eff_min_gap >= 0.08s`, `_first_cap = 0.15s`) cho **tất cả các chương chuyện (`ch_idx not in (0, 999)`)** thay vì chỉ chương cuối để tránh rớt `timing_conflict`.
  - `scripts/video_qa.py`: thêm `BLOCK` `SRT_EMOTION_TAG_LEAK` trong `evaluate_gate4_media(..., srt_path=...)` (tự động dò `longform_voice.srt`); thêm `WARN` `VOICE_TIMING_CONFLICT_HIGH` trong `evaluate_gate2_voice()` khi rớt `>= 15%` (`>= 5` lượt); bổ sung `critic_status`, `critic_score`, `critic_summary`, `top_issue` vào `summarize_qa_report()`.
  - `scripts/webapp/app.py`: tự chạy **Gate 5 AI Critic** ngay cuối Bước 5 sau khi xuất MP4 (khi `qa_gate_mode != "off"`, fail-soft không hủy MP4 đã xuất) và ghi tóm tắt vào log + `qa_summary`.
  - `scripts/webapp/static/index.html`: hiển thị thanh tóm tắt **AI Review / QA** nhỏ gọn (`flex-wrap sm:flex-nowrap`) kèm nút **`📋 Xem chi tiết`** ngay dưới thanh `Lời AI` trên thẻ Kho Video.
  - `scripts/test_video_qa.py` & `scripts/test_pipeline_smoke.py`: thêm `test_v1193_*` (**`149/149` OK**), cập nhật 2 regex cũ (`test_face_hook_*`, `test_v94_*`), `vm.Script` 3/3 OK, Playwright 3 viewport (`1280×800`, `390×844`, `320×568`) **`0px` overflow**.

- **`v119.0` (Phương án 1 · GĐ 1 + GĐ 2 — Hệ thống AI QA 5 Tầng, Chốt chặn `Stop-on-Blocker` cô lập theo job & nút `🤖 AI Review Video`):**
  - `scripts/video_qa.py`:
    - Xây dựng lõi kiểm định 5 tầng (`evaluate_gate1_script`, `evaluate_gate2_voice`, `evaluate_gate3_privacy`, `evaluate_gate4_media`, `evaluate_gate5_critic`) + `run_full_video_qa()` + CLI.
    - **Gate 2 (Giọng & Fallback):** Bắt lỗi fallback sang Edge/đổi engine bằng metadata/log thật của TTS (`fallback_counts`, `line_records`, `rpd_exhausted`, Voice Identity Lock); F0 (Hz) (`estimate_pcm_f0_hz`) chỉ dùng làm cảnh báo phụ (`WARN`, không bao giờ `BLOCK`) so sánh theo median riêng từng speaker (ưu tiên câu cảm xúc thường làm baseline) và nới dung sai lên ±45% cho câu cảm xúc mạnh (`excited`, `surprised`, `dramatic`, `amused`).
    - **Gate 3 (Che mặt 3D & Contact Sheet):** Tính tỷ lệ `gaussian` fallback trên **tổng số frame có phát hiện khuôn mặt** (`face_detected_frames`, không chia cho `total_frames`); phát hiện nhấp nháy `ai_face_3d` ↔ `blur` (`flicker_transitions`) và chuỗi blur kéo dài (`max_blur_streak_sec`). `build_contact_sheet()` cắt lưới `3x3`/`4x3` từ **video đã che mặt** và in rõ nhãn timestamp (`#NN MM:SS.s`) ở góc trên trái từng ô.
    - **Gate 5 (AI Critic & `local_only`):** Khi `local_only=True`, tuyệt đối chỉ gửi text/JSON (`images=()`, không gửi ảnh contact sheet).
    - **Schema `qa_report.json`:** Có đủ `input_hash`, `rubric_version` (`qa_rubric_v1`) để cache QA; mọi lỗi đều gắn `target_ref` (`chapter`/`line`/`clip_id`/`speaker`) và `retry_action` (`resynth_line` | `rerender_segment` | `rewrite_script` | `manual_review`).
  - `scripts/face_privacy.py` & `scripts/longform_vlog.py`:
    - Thêm `stats_out` vào `apply_face_privacy_to_clip()` / `_apply_roi_mask()` và tổng hợp `privacy_telemetry` theo từng segment trong `build_longform_vlog()`.
    - Ghi `line_records` (engine yêu cầu vs thực tế, `actual_voice_id`, `rpd_exhausted`, `f0_hz`, `start_sec`) và `vieneu_to_edge` trong `synthesize_longform_narration()`.
  - `scripts/webapp/app.py`:
    - Thêm `PipelineGateBlockedError`, `qa_gate_mode` (`stop_on_blocker` mặc định | `warn_only` | `off`), `qa_override_gates`, `qa_local_only` xuyên suốt `OneClickPipelineReq` → `_req_for_project()` → Queue → `lf_meta` → `load-config`.
    - Cô lập batch queue: khi job bị chặn QA, chỉ gắn trạng thái `BLOCKED_AT_GATE_X` cho riêng job đó, worker tự chạy tiếp các project còn lại trong lô (không dùng `paused` chung), giữ cứng cấm auto-retry khi `429 RPD exhausted`, hỗ trợ `override_qa_gate` trong `/api/pipeline/history/{log_id}/requeue`.
    - Thêm 3 endpoint: `GET /api/outputs/ai-review`, `POST /api/outputs/ai-review`, `GET /api/outputs/qa-contact-sheet` và trả `qa_summary` trong `/api/projects/outputs`.
  - `scripts/webapp/static/index.html`:
    - Thêm bộ chọn `#auto-qa-gate-mode` & `#chk-qa-local-only` trong `#auto-pipeline-modal`.
    - Hiển thị badge `🛑 BLOCKED_AT_GATE_X`, cảnh báo `⛔ 429 RPD · Không auto-retry` và nút **`⏭️ Bỏ qua cảnh báo & Chạy tiếp (Override)`** trong mục Cần xử lý & Tab Nhật ký.
    - Thêm badge QA + nút **`🤖 AI Review Video`** trên thẻ Kho Video và modal `#ai-review-modal` (lưới 5 tầng, ảnh Contact Sheet đã che mặt có timestamp, `local_only`, danh sách lỗi có `target_ref` & `retry_action`).
  - `scripts/test_video_qa.py` & `scripts/test_pipeline_smoke.py`: thêm 8 test chuyên sâu cô lập 100% + `test_v1190_automated_5gate_video_qa_and_batch_blocker_isolation`, kiểm chứng `node --check` + Playwright `1280×800`, `390×844`, `320×568` (`0` lỗi, `0px` overflow).
- **`v119.1` (Sửa 12 lỗi hậu kiểm QA 5-Gate, Voice Telemetry, Checkpoint Override & Mobile Overflow):**
  - `scripts/longform_vlog.py`: sửa nhánh Gemini whole-block hardcode `actual_engine="gemini_tts"`/`rpd_exhausted=False` khi fallback sang Edge-TTS; cô lập `synth_meta` theo từng block + `_sentence_meta_cache` (không rò rỉ `_last_synth_meta` qua cache hit hoặc bị ghi đè bởi câu sau trong block nhiều câu); bổ sung `synth_meta` cho Opening/Trailer teaser và nhánh fallback F5/Piper/slot-0; lưu/nạp sidecar `seg_XXXX.priv.json` khi dùng cache segment để Gate 3 không mất telemetry sau checkpoint resume.
  - `scripts/video_qa.py`: tránh false-positive `BLOCK` khi `f5_tts` chạy `expressive_voice_mode="vieneu"` (`actual_engine="vieneu_clone"`); bổ sung kiểm tra tổng hợp (aggregate) Gate 3 trên toàn video cho các clip ngắn (<10 frame có mặt/clip); đổi Gate 5 khi AI Critic trả sai định dạng JSON từ `PASS (85)` sang `WARN (CRITIC_PARSE_ERROR)`; truyền `tts_engines` vào Gate 1 trong `run_full_video_qa()`; chuyển `qa_reports_dir(..., create=False)` để các lệnh GET chỉ đọc không tự tạo thư mục `_qa_reports/` trên đĩa.
  - `scripts/face_privacy.py`: ghi đủ `total_frames` và `fps` vào `stats_out` cả khi clip không phát hiện khuôn mặt.
  - `scripts/webapp/app.py`: sửa Gate 1 đọc nhầm `.get("engine")` thành `.get("tts_engine")` (gồm cả khách mời C/D); thêm `qa_gate_mode` & `qa_local_only` vào `PIPELINE_DEFAULT_KEYS`; chuẩn hóa `qa_gate_mode` hợp lệ trong `_req_for_project()`; cho phép `qa_gate_mode="off"` tắt cả `_check_longform_prerender_gate`; lưu checkpoint Bước 3 gắn cờ `qa_gate2_blocked=True` trước khi chặn Gate 2 để nút Override nhảy thẳng sang Bước 4 (không gọi lại Gemini 429) còn Retry thường vẫn tạo giọng mới.
  - `scripts/webapp/static/index.html`: thêm nút lọc `🛑 Chặn QA` (`tab10-cnt-blocked`) ở Tab 10, gắn nhãn `qa_critic` & icon `🛑` ở session history, đóng `#ai-review-modal` bằng phím `Escape`, và sửa `shrink-0` → `min-w-0 max-w-full` ở hàng nút Tab 10 (xóa lỗi tràn ngang 437–507px trên iPhone `390×844` / `320×568`).
  - `scripts/test_video_qa.py`: nâng lên 11 test (`150/150` toàn bộ 4 bộ test OK, Playwright `3` viewport `0` lỗi `0px` overflow, kiểm tra trực quan ảnh Contact Sheet `16:9` & `9:16`).

## Auto-QA 5-Gate Stage-Gate, Config Parity Contract & Voice Fixes (`v114.6`–`v119.2` · 02/01/2027)

- **`v119.2` (Config Parity Contract 3 lớp + Vá trọn 4 lỗi mất cấu hình theo Project):**
  - `scripts/webapp/static/index.html`:
    - Tạo nguồn sự thật duy nhất **`MODAL_FIELD_REGISTRY`** (83 trường trực tiếp) + `MODAL_SPECIAL_CONTROL_IDS` (11) + `MODAL_UI_ONLY_CONTROL_IDS` (17) phủ 100% **111 control** trong `#auto-pipeline-modal`, kèm helper toàn cục `_setModalElVal`, `_setModalElChk`, `_readModalField`, `_applyRegistryFieldsToDom`.
    - Vá lỗi chí mạng **`ReferenceError: setVal is not defined`** trong `loadLongformClips()` (dòng 15352 cũ) khiến 25+ trường bên dưới không nạp được và `state.longformTimelineProjectId` bị reset làm `saveProjectCastConfigNow()` âm thầm thoát không lưu.
    - Xóa sạch dữ liệu cũ (`clearOnSwitch: true`) khi chuyển từ Project A sang Project B rỗng (chống dính tên nhân vật / disclaimer / sticker / brief chéo).
    - Tự động build payload `saveAutoPipelineDefaults()` từ `MODAL_FIELD_REGISTRY.filter(f => f.saveInDefaults)` (đảm bảo luôn lưu `qa_gate_mode`, `qa_local_only`, `enable_extra_overlays`, `enable_channel_hud`, `allow_ai_overlap`, `secondary_voice_accent`, bộ `insert_*`…).
    - Bổ sung auto-save có chốt an toàn (`blur` + `input` debounce) cho Brief (`longform-topic-note` / `short-story-note`), chỉ lưu khi khớp đúng `dataset.projectId` đang mở.
  - `AGENTS.md`: ghi cứng **Config Parity Contract** vào mục Shift Left.
  - `scripts/test_pipeline_smoke.py`: thêm `test_v1192_config_parity_contract` (kiểm tra tự động HTML ↔ `MODAL_FIELD_REGISTRY` ↔ `OneClickPipelineReq` ↔ `PIPELINE_DEFAULT_KEYS` ↔ `_req_for_project()`, cấm gọi `setVal(` cục bộ trong `loadLongformClips`).
  - **Kiểm chứng:** `147/147` tests (`test_pipeline_smoke`, `test_video_qa`, `test_face_emoji_mask`, `test_mcp_v2`) OK; inline JS `vm.Script` 3/3 OK; Playwright Chromium thật trên `1280×800`, `390×844`, `320×568` xác nhận 0 `ReferenceError`, 0 dính chéo, lưu Project B & defaults thành công, 0px tràn ngang.

- **`v118.8` (Mở khóa sáng tạo AI Đạo diễn & "hồn" cho mọi vibe + Khắc phục lỗi lớp mờ khi che mặt bằng Model `ai_face_3d`):**
  - `scripts/longform_vlog.py`:
    - Tách `_long_cov_rule` theo nhóm vibe: nhóm kể chuyện/sâu lắng (`_story_soul_vibes`: `cinematic_deep`, `retro_nostalgia`, `travel_vlog`, `food_cafe`, `docu_natgeo`, `outdoor_picnic`, `daily_story`, `couple_podcast`) đi theo mạch **Mở bối cảnh → Chi tiết gợi cảm giác → Đúc kết có dư âm**, cho phép khoảng nghỉ `3.5–5.5s` thay vì bị ép hài `Setup → Khịa ngược → Lật kèo`.
    - Mở rộng Pass 2 Writer's Room (`_punch_up_comedy_script(..., polish_mode=...)`) sang **toàn bộ vibe** với nhánh `story_soul` (`+soul`, mặc định `emotion="chill"` thay vì `"amused"`), vẫn giữ nguyên khóa mật độ thoại & tag cảm xúc theo engine.
    - Thêm `_should_apply_emotion_prosody()` bỏ FFmpeg pitch-shift chồng lớp lên `gemini_tts`, `vieneu_preset` và `f5_tts` chế độ `vieneu`; bỏ ép `strong`/`excited` ở `Ch0`/`Ch1` trên vibe trầm (`_calm_hook_vibe`).
    - Mở rộng `camera_fx` thêm `slow_push_in` (zoom êm 1.0→1.06 điện ảnh, tối đa 4) và `soft_bw_memory` (tông hoài niệm `hue=s=0.22`, tối đa 3) xuyên suốt prompt → normalize → `director_cues` → `audio_cues` → FFmpeg render + hash cache (`spz`/`sbw`).
    - Thêm `_select_director_bgm_sample()` ưu tiên bài khớp vibe rồi lấy mẫu đều toàn kho (`limit=36`, bỏ cắt mù `[:24]`); co giãn `_max_sfx_drops` theo độ dài video; làm mượt `sidechaincompress` (`ratio=3.2:release=520`) cho vibe điện ảnh/sâu lắng.
  - `scripts/face_privacy.py` & `scripts/face_swap_3d.py`:
    - Giữ lại & nội suy mượt **5 điểm landmark (`kps`)** qua `detect_and_embed()` → `kf_list` → `_build_masked_frame_boxes()` (dịch chuyển theo EMA smoothing, giữ nguyên 9-tuple `(x1, y1, x2, y2, icon_id, b_style, b_model, is_pad, kps)` qua `_dedupe_frame_boxes()`).
    - Truyền `hint_kps` vào `swap_face_in_roi()` làm điểm dự phòng khi quét lại ROI bị trượt (giảm nháy lớp mờ Gaussian & tăng tốc khi chuyển động/ngược sáng).
    - Nới ngưỡng góc nghiêng từ `yaw_asym > 0.72` → `1.18` (giữ được góc 3/4 `~65°` trên Model 3D, chỉ mờ khi thật sự quay ngang gắt) và điều chỉnh tỷ lệ `eye_dist`/`mouth_mid_y` theo `padding = 1.25` (`0.11`, min box `16px`).
  - `scripts/test_pipeline_smoke.py` & `scripts/test_face_emoji_mask.py`: thêm `test_v1188_*` (cô lập 100%), cập nhật `test_v108` (`yaw_asym > 1.18`) và `test_v1184` (9-tuple).

- **`v118.7` (Mở khóa trọn bộ luồng cảm xúc `+punchup`/`+density`/tempo + Thư viện nghe thử MP3 vĩnh viễn `06_assets_audio/voice_previews/`):**
  - `scripts/longform_vlog.py`:
    - Mở khóa `_punch_up_comedy_script()` và `_expand_underdense_script()`: nhận `director_emo_profile` + `serious_ctx`, giữ nguyên & chủ động chèn thẻ cảm xúc theo đúng engine (`gemini`/`mixed` 5 thẻ, `vieneu` 2 thẻ `[cười]`/`[thở dài]`, `vietvoice`/`f5` cấm `[...]`), mở rộng `valid_emotions` gồm `whisper` và `throat_clear`.
    - Đồng bộ prompt `vieneu` dồn hẳn vào 2 thẻ bản địa đang hoạt động (`[cười]`, `[thở dài]`), bỏ nhắc `[hắng giọng]` bị lọc.
    - Bảo vệ nhịp thở cảm xúc: câu có `sigh`/`whisper`/`dramatic`/`chill` hoặc thẻ `[cười]`/`[thở dài]`/`[thì thầm]` chỉ chuẩn hóa nhẹ (`3.85–5.05 wps`, `max_factor=1.12`) thay vì tua nhanh `1.28–1.34×`.
    - Vá `known_voices` nhận alias cũ `gemini_sadachbia_nu_hoat` cho khách mời C/D.
  - `scripts/voice_engine.py`, `scripts/webapp/app.py`, `scripts/build_voice_previews.py`, `.gitignore`:
    - Thêm thư viện nghe thử MP3 cố định (`06_assets_audio/voice_previews/`, gitignored), `get_permanent_voice_preview_path()`, `ensure_permanent_voice_preview()` (tạo 1 lần duy nhất, phát `< 50ms`, **0 RPD**, **0 VRAM**, phát được cả khi hết RPD/đang render), CLI `scripts/build_voice_previews.py` tạo sẵn **46 file `.mp3`** (`30` Gemini `south` + `8` VieNeu Nam + `6` VietVoice Nam + `2` Edge).
  - `scripts/test_pipeline_smoke.py`: thêm `test_v1187_emotion_unlock_and_permanent_voice_previews`, cô lập `VOICE_PREVIEWS_DIR` trong `test_v116_v117` và cập nhật `test_v1183`.

- **`v118.6` (Khóa đồng nhất "1 nhân vật = 1 giọng" + Sửa giới tính `Sadachbia` + Tối ưu Flexible V3, `mixed` tag & PWA bottom nav):**
  - `AGENTS.md`: ghi cứng quy tắc **Voice Identity Lock ("1 nhân vật = 1 giọng nói duy nhất")** vào chốt chặn Shift Left.
  - `scripts/voice_engine.py`: sửa `Sadachbia` sang đúng giới tính **Nam** (`gemini_sadachbia_nam_hoat`, `edge_voice="vi-VN-NamMinhNeural"`, cập nhật nhóm Nữ `14` / Nam `16`, giữ alias `gemini_sadachbia_nu_hoat` → `gemini_sadachbia_nam_hoat`); gắn cố định 1 mẫu giọng Nam Bộ chuẩn F0 (`vietvoice_sample_file`) cho từng preset `VIETVOICE_SOUTHERN_VOICE_CATALOG` + `_extract_vietvoice_fixed_ref()` + truyền thẳng `reference_audio`/`reference_text` (bỏ `random.choice()` ở `select_sample()`) và hỗ trợ `pitch_pct` nhẹ `±2%`.
  - `scripts/longform_vlog.py`: nâng cache `"vietvoice-v1"` → `"vietvoice-v2-locked"`, truyền `sample_file` + `pitch_pct` (chặn `amused`/`excited` nâng pitch trong cảnh trang nghiêm); trừ quỹ `speech_windows_tl` ước lượng (`min(prot*0.25, cdur*0.20)` cho Flexible V3) khi tính `dlg_turns_target` (`nonstop`: `max(8, min(16, round(eff/3.8)))`) để không rớt các câu chốt cuối chương; nâng cấp prompt `mixed` chủ động chèn `[cười]`/`[thở dài]`/`[hắng giọng]`/`[thì thầm]`/`[ngạc nhiên]`.
  - `scripts/webapp/app.py`: truyền `sample_file` vào `/api/voice/preview` và nâng cache preview lên `"prev-v2"`.
  - `scripts/webapp/static/index.html`: ghim `#pwa-bottom-nav` bằng GPU layer (`translate3d(0,0,0)` + `will-change: transform` + `width: 100%`) tránh nổi giữa màn hình khi cuộn trên iOS Safari.
  - `scripts/test_pipeline_smoke.py`: cập nhật `test_v116_2` (14 Nữ / 16 Nam) và thêm `test_v1186_voice_identity_lock_sadachbia_and_vietvoice_fixed_ref`.

- **`v118.5` (Mở khóa 8 giọng VieNeu Miền Nam + Tích hợp `VietVoice-TTS` ONNX Miền Nam + Engine F5-TTS cho giọng mẫu + AI Đạo diễn phân tag theo Engine):**
  - Cài `vietvoicetts-0.1.0` (`--no-deps`, giữ nguyên `onnxruntime-gpu==1.26.0` CUDA 12.8). Tải sẵn `~/.cache/vietvoicetts/model-bin.pt`.
  - `scripts/voice_engine.py`: thêm `VIENEU_SOUTHERN_VOICE_CATALOG` (8 giọng Nam Bộ 48kHz có sẵn trong `voices_v3_turbo.json`: `Adam`, `Thái Sơn`, `Minh Triết`, `Đức Trí`, `Thùy Dung`, `Thục Đoan`, `Mỹ Duyên`, `Kim Thanh`) và `VIETVOICE_SOUTHERN_VOICE_CATALOG` (6 giọng Nam Bộ ONNX `area="southern"`), tổng `51` preset; thêm `synth_vieneu_preset_wav()`, `has_vietvoice_tts()`, `map_emotion_to_vietvoice()`, `_resolve_vietvoice_sample_args()` (chặn lỗi `select_sample()` fallback về `sample_metadata[0]`, khóa cứng giới tính + vùng miền), `get_cached_vietvoice_model()`, `release_cached_vietvoice_model()`, `synth_vietvoice_tts_wav()`.
  - `scripts/longform_vlog.py`: thêm `_resolve_director_emotion_profile()` & 5 nhánh prompt AI Đạo diễn theo engine (`gemini`, `vieneu`, `vietvoice`, `f5`, `mixed` — bắt buộc cảm xúc & cấm bịa tag `[...]` trên VietVoice/F5); nối `vieneu_preset` & `vietvoice_tts` vào `_synth_one_sentence()` + cache riêng (`vieneu-preset-v3`, `vietvoice-v1`) + giải phóng VRAM VietVoice trước Remotion; giữ nguyên tag cảm xúc cho `vieneu_preset`/`gemini_tts` ngay cả khi `expressive_voice_mode="off"`.
  - `scripts/webapp/app.py`: đổi mặc định `expressive_voice_mode` sang `"off"` (ưu tiên F5-TTS giữ chuẩn giọng mẫu Nam/Trung/Bắc, vẫn giữ `"vieneu"` nếu đã lưu); mở rộng `/api/voice/preview` hỗ trợ `vieneu_preset`, `vietvoice_tts`, `f5_tts`; truyền `voice_preset`/`secondary_voice_preset` vào cả 2 điểm gọi `generate_longform_chapter_script()`; hiển thị `VietVoice` trong tóm tắt engine Bước 3.
  - `scripts/webapp/static/index.html`: thay `<input type="hidden">` bằng `<select id="auto-expressive-voice-mode">` (`F5-TTS` mặc định / `VieNeu-TTS`), gỡ toàn bộ hardcode `'vieneu'`, lưu/nạp theo project, cập nhật `_describeVoiceHint()` và dòng `🔊 Engine:` ở thẻ video.
  - Sửa lỗi chính tả Whisper trong 2 file ref text người dùng (`voice_20270101_075309.txt`, `voice_20261222_165805.txt` — gitignored).
  - `scripts/test_pipeline_smoke.py`: thêm `test_v1185_southern_offline_tts_and_engine_aware_director` và cập nhật allowlist `test_v109`.

- **`v118.4` (Chống che mặt chồng lấn + Tăng tốc che mặt `27.7×` bằng Gói A + CUDA `onnxruntime-gpu==1.26.0`):**
  - `scripts/face_privacy.py`: thêm `_dedupe_frame_boxes()` khử chồng lấn per-frame (`IoU >= 0.30` hoặc `center_dist < 0.55 * min_dim`, ưu tiên `box detect thật > box đệm`, `ai_face_3d > gaussian/pixelate > emoji`, trả đúng 7-tuple); thu gọn `pad_edge_frames` tối đa `0.25s` tránh bóng ma; chỉnh `step = max(2, int(round(fps / 10.0)))` (~10Hz cho cả 30fps & 60fps).
  - `scripts/face_swap_3d.py`: nạp DLL CUDA/cuDNN từ `torch/lib`, chạy `CUDAExecutionProvider` với trần VRAM cứng **`768 MB`** + tự fallback CPU nếu init lỗi; giải phóng `gc.collect()` + `torch.cuda.empty_cache()` trong `release_face_swap_cache()`; thu gọn ROI `<= 320px` trước khi chạy YuNet.
  - Môi trường venv: cài `onnxruntime-gpu==1.26.0` (CUDA 12.x + cuDNN 9.x khớp `torch 2.11.0+cu128`; bản `1.32.0` yêu cầu CUDA 13).
  - `scripts/test_pipeline_smoke.py`: thêm `test_v1184_dedupe_frame_boxes_dynamic_step_and_roi_downscale`.
  - **Kiểm chứng:** Benchmark `virtual_girl_3d.jpg` (800×800): **`2,534.9 ms → 91.5 ms`** (**`27.7×`** nhanh hơn, `CUDAExecutionProvider` hoạt động); **`114/114`** `test_pipeline_smoke.py` OK (`27.6s`).
- **`v118.3` (`8909fa3` — Bịt nốt 3 điểm đốt RPD Gemini TTS còn lại):**
  - `scripts/voice_engine.py`: thêm `_get_gemini_tts_model_cooldown_left()` hợp nhất cooldown RAM + đĩa (`gemini_tts_usage.json`) trong `synth_gemini_tts_wav()` để không gọi lặp `429` sau restart server; tách `_synth_short_gemini_batch_beats()` gom kịch bản clip ngắn (`<= 130` từ) thành **1 API call duy nhất** rồi tách bằng `_split_batch_pcm_by_silence()` + lưu cache riêng từng beat (fail-soft về gọi lẻ nếu cắt chưa sạch, `retries=2`).
  - `scripts/longform_vlog.py`: hạ `retries=2` cho lệnh gọi Option B batch.
  - `scripts/webapp/app.py`: chặn sớm HTTP `429` trong `/api/voice/preview` khi `is_gemini_tts_all_rpd_exhausted()`.
  - `scripts/test_pipeline_smoke.py`: thêm `test_v1183_gemini_disk_cooldown_short_batch_and_retry_cap`.
  - **Kiểm chứng:** `113/113` `test_pipeline_smoke.py` OK.
- **`v118.2` (`9264320` — Vá lỗi cắt cụt `speechMetadata.style` ở `320` ký tự + Quy tắc Shift Left Self-Review):**
  - `scripts/voice_engine.py`: đưa `emo_dir` lên trước `style_hint` trong `_build_gemini_tts_style()` và nâng trần độ dài từ `320` lên `480` ký tự.
  - `scripts/longform_vlog.py`: rút gọn câu lệnh nghỉ đoạn `b_style` thành `"Pause 1.0s silently between paragraphs."`.
  - `scripts/test_pipeline_smoke.py`: bổ sung vòng quét toàn bộ 30 giọng Gemini × 7 cảm xúc xuyên qua `_build_gemini_tts_style()` thật để đảm bảo không bị cắt cụt `emo_dir` hay lệnh nghỉ đoạn.
  - `AGENTS.md` & `C:\Users\admin\.gemini\config\GEMINI.md`: bổ sung chốt chặn bắt buộc **Tự Self-Review `git diff` + Kiểm tra hàm tiêu thụ cuối & Tự Fix trước khi commit/bàn giao**.
  - **Kiểm chứng:** `112/112` `test_pipeline_smoke.py` OK.
- **`v118.1` (`47a99d9` — Smart Emotion-Bucketed Gemini TTS Batching + sửa rơi cảm xúc `whisper`/`throat_clear`):**
  - `scripts/voice_engine.py`: thêm helper `is_gemini_tts_all_rpd_exhausted()`.
  - `scripts/longform_vlog.py`: gom lô theo `(speaker_slot, emotion_bucket)` (tách riêng `amused`, `excited`, `surprised`, `dramatic`, `whisper`, `sigh`, `throat_clear`, `chill`) thay vì 1 mô tả chung; truyền đúng `emotion=bucket_emo` cho `GEMINI_TTS_EMOTION_DIRECTIONS`; thêm `_sanitize_batch_turn_text()` loại bỏ dấu `...`/`…` nội bộ và đổi separator từ `"\n\n...\n\n"` sang `"\n\n"` (`<= 6` lượt / `125` từ); thêm ngắt sớm `_notify_rpd_exhausted()` ngay khi cả 2 model 3.8 hết RPD; bổ sung `whisper`, `throat_clear` vào `_EMOTION_PROSODY_MAP` và `chuckle`, `gasp` vào `_EMOTION_ALIASES` để giữ trọn cảm xúc ở cả Option A và Option B.
  - `scripts/test_pipeline_smoke.py`: cập nhật `test_v117_1_*` (separator `"\n\n"`, tách rõ excited/chill) và thêm `test_v1181_smart_emotion_bucketed_gemini_batching`.
  - **Kiểm chứng:** `112/112` `test_pipeline_smoke.py` OK.
- **`v118.0` (`71fc882` — Chặn `ai_face_3d` nhảy sang emoji sticker + Khóa ổn định màu giọng VieNeu-TTS):**
  - `scripts/face_privacy.py`: trong `_apply_roi_mask()`, khi `box_style == "ai_face_3d"` và không bám được 5 điểm mốc (góc nghiêng sâu/quay lưng), fallback thẳng sang làm mờ mềm `gaussian` (hoặc `pixelate` nếu style gốc là `pixelate`) thay vì dán emoji đè lên mặt nhân vật 3D.
  - `scripts/longform_vlog.py`: thu hẹp `_VIENEU_EMOTION_PARAMS` (temperature `0.62–0.74`, pitch `±1.5%`, trần delivery `0.76`) và nâng cache key `"vieneu-v3turbo-v2"` → `"vieneu-v3turbo-v3"` để giữ màu giọng VieNeu-TTS ổn định xuyên suốt video dài.
  - `scripts/test_pipeline_smoke.py`: cập nhật `test_v97_*` và thêm `test_v1180_vieneu_timbre_lock_and_ai_face_gaussian_fallback`.
  - **Kiểm chứng:** `111/111` `test_pipeline_smoke.py` OK, `3/3` `test_vieneu_expressive_voice.py` OK.
- **`v117.9` (`4bd05ad` — Tách sạch Tab `Giọng Mẫu` khỏi Project đang mở):**
  - `scripts/webapp/app.py`: `list_voice_save_directories()` chỉ trả kho dùng chung `03_voice_clone/voices` & `06_assets_audio` (loại bỏ `02_video_tho`, `04_workspace`, và `_orig_backup`).
  - `scripts/webapp/static/index.html`: đưa `Chọn video / audio từ thiết bị (iPhone / PC)` (`#v-local-file`) làm nguồn chính kèm chú thích file chỉ dùng tạm và thanh trạng thái `#v-source-active-badge` + nút `✕ Bỏ chọn` (`clearVoiceSourceMedia()`); giấu dropdown `#v-source-select` vào `<details id="v-project-source-details">` đóng mặc định và không tự chọn sẵn clip của Project trong `loadVoiceStatus()`; xóa `02_video_tho`/`04_workspace` khỏi `#v-save-dir`.
  - `scripts/test_pipeline_smoke.py`: thêm `test_v1179_voice_extractor_decoupled_from_project`.
  - **Kiểm chứng:** `node --check: ALL OK`, `109/109` `test_pipeline_smoke.py` OK, Playwright `1280×800`/`390×844`/`320×568` (`detailsOpen=false`, `srcValue=""`, `badDirs=[]`, `0` console error, `0px` overflow).
- **`v117.8` (`d6dcf50` — Gỡ persona mặc định ở Tab Giọng Mẫu + Thống nhất lưu/nạp trọn bộ cấu hình modal theo từng Project):**
  - `scripts/webapp/app.py`: ẩn 2 file ref nội bộ `hoai_my_local_ref` và `nam_minh_local_ref` khỏi `list_voice_profiles()` (vẫn giữ nguyên `.wav` trên đĩa cho `hybrid_f5_ref`).
  - `scripts/webapp/static/index.html`: gỡ khung `👤 Nhân vật & Sticker mặc định` khỏi thẻ giọng mẫu và bỏ đoạn `onAutoVoiceChanged()` tự ghi đè tên/sticker nhân vật từ `state._voicePersonaMap`; thống nhất auto-save dùng `captureCurrentModalConfig(pid)` cho mọi control trong `#auto-pipeline-modal` (thay `_AUTO_SAVE_PROJECT_IDS` bằng `_AUTO_SAVE_SKIP_IDS`, xóa `face_blur_*`/`plate_blur_*`/`trailer_next_project_id` khỏi auto-save payload để không ghi đè `faces.json` hay dính HTTP 409); tách riêng `longform_target_duration_sec`/`short_target_duration_sec` và `product_note`/`short_story_note`; bổ sung đủ các trường còn thiếu vào `ensureProjectConfigLoaded()`, `applyModalConfigToDom()` và `loadLongformClips()` (gồm `secondary_voice_accent`, `auto_render_360p`, `draft_skip_privacy`, `preserve_longform_script`, `show_mihu_brand`, `listen_before_render`, `pause_for_narration_review`, `icon_density`, `visual_theme`, `preserve_clips`, `regenerate_script`, `disable_flash_shake`, `enable_extra_overlays`, `enable_channel_hud`, `trailer_hook_text`); ngừng `openAutoPipelineModal()` ghi đè `disable_vibe_filter` đã lưu hoặc gọi `restoreAutoModalDraft()` đè cấu hình project ngắn; nạp đúng cấu hình riêng khi `short_tiktok` chỉ có 1 project trong `syncMultiProjectPager()`.
  - `scripts/test_pipeline_smoke.py`: thêm `test_v1178_hide_local_ref_and_unified_project_modal_persistence`.
  - **Kiểm chứng:** `node --check: ALL OK`, `108/108` `test_pipeline_smoke.py` OK, live `/api/voice/status` ẩn đủ 2 ref nội bộ, Playwright `1280×800`/`390×844`/`320×568` (`0` console errors, `0px` overflow, auto-save + close/reopen reload + giữ nguyên Brief `174` ký tự OK, đã khôi phục config gốc).
- **`v117.7` (Nhãn engine/cảm xúc rõ ràng, cảnh báo Fallback live & Banner RPD trước khi bấm Tạo):**
  - `scripts/voice_engine.py`: đổi tiêu đề 3 nhóm `<optgroup>` ghi rõ `VieNeu-TTS GPU · Có cảm xúc`, `Gemini 3.8 TTS · Cảm xúc + Vùng miền`, `Edge-TTS Online · Không có cảm xúc/cười`.
  - `scripts/longform_vlog.py` & `scripts/webapp/app.py`: đếm `_fallback_counts` (`gemini_to_edge`, `vieneu_to_f5`), đẩy cảnh báo `⚠️ Gemini hết RPD -> Fallback Edge` trực tiếp qua `progress_cb` + log + tóm tắt engine thật (`Gemini/VieNeu/F5/Edge`) ở Bước 3.
  - `scripts/webapp/static/index.html`: thêm nhãn gợi ý động dưới từng ô chọn giọng A/B/C/D, tự làm mờ/disable ô `Vùng miền` khi không phải Gemini, và banner cảnh báo `#auto-gemini-rpd-warn` ngay trên nút Tạo Video khi cả 2 model 3.8 hết RPD.
- **`v117.6` (`7216dab`, `c28ab2d` — Khôi phục giọng mẫu F5-TTS Clone của người dùng):**
  - `scripts/voice_engine.py`: đưa lại `_discover_f5_voice_profiles()` (`f5_clone_default` + `f5_profile:*`, bỏ qua `_orig_backup`) vào `list_free_voice_catalog()` và `resolve_voice_preset()`, giữ nguyên 2 giọng Edge sạch + 30 giọng Gemini TTS.
- **`v117.5` (`70ffdd9`, `0a9b8e7`, `21f8599` — Bộ đếm lượt gọi Gemini TTS bền vững + Pill `🎙️ Gemini TTS` trên thanh trạng thái):**
  - `scripts/voice_engine.py`: lưu `04_workspace/gemini_tts_usage.json` theo ngày Pacific Time (`UTC-8`, khớp lịch reset RPD Google ~14h–15h VN), tự đếm `api_calls`, `cache_hits`, `batch_saved`, `rpd_exhausted_until` (hợp nhất với cooldown trong RAM); `get_gemini_tts_usage_summary()` không bao giờ lộ key.
  - `scripts/longform_vlog.py`: ghi `batch_saved` khi Option B batch thành công.
  - `scripts/webapp/app.py`: gắn `gemini_tts_usage` vào `GET /api/overview` và thêm endpoint nhẹ `GET /api/system/tts-usage`.
  - `scripts/webapp/static/index.html`: thêm pill `#badge-gemini-tts` (`🎙️ Gemini TTS · X/200`) trong `#system-status-bar` + popup chi tiết `#gemini-tts-usage-modal` (từng model `3.8-flash-tts`/`3.8-flash-lite-tts`, cache hit, batch tiết kiệm, tự poll 30s).
- **`v117.3` + `v117.4` (`2b2f4ca`, `63fd271`):**
  - `scripts/voice_engine.py`: thêm `_is_true_rpd_exhaustion()` kiểm tra chính xác `details[].violations[].quotaId`/`quotaMetric` chứa `perday`/`per_day` hoặc `retryDelay >= 600s` (không khóa oan 3600s khi 429 RPM/TPM ngắn); thêm `GEMINI_TTS_EMOTION_DIRECTIONS` (`amused`/`laugh`/`chuckle`, `sigh`, `throat_clear`, `whisper`, `surprised`/`gasp`, `excited`, `dramatic`, `chill`) nối vào `speechMetadata.style` (nâng cap `320` ký tự, 0 lọt prompt).
  - `scripts/longform_vlog.py`: nâng `nonstop` `dlg_turns_target` (`round(avg_ch_dur / 3.4)`, `12–18` lượt/chương), ghim câu đầu chương 1+ tối đa `win_st + 0.45s` và nén khoảng nghỉ giữa lượt `<= 0.25s`; bóc thẻ `[cười]`, `[thở dài]`, `[hắng giọng]`, `[thì thầm]`, `[ngạc nhiên]` vào `block_emotion` cho Gemini 3.8 (kể cả gợi ý diễn xuất ở `b_style` của Option B batch).
  - `scripts/webapp/static/index.html`: hiển thị `Gemini X` trong dòng `🔊 Engine:` và badge vàng `⚠️ Fallback Edge` trên thẻ video nếu chọn `gemini_*` nhưng rơi 100% về Edge-TTS.
- **`v117.2` (`4399fff`):** Loại bỏ hoàn toàn `gemini-3.1-flash-tts-preview` khỏi `GEMINI_TTS_ALLOWED_MODELS`, `_GEMINI_TTS_FAILOVER_MODELS` và dropdown khi có `gemini-3.8*` — khóa cứng 100% dòng `3.8-flash-tts` → `3.8-flash-lite-tts`.
- **`v117.1` (`69a9462`, `199a036` — Gemini TTS Batch-by-Speaker Option B + Block-Level Fallback Option A + Tier-1 Rate):**
  - `scripts/voice_engine.py`: giảm `_GEMINI_TTS_MIN_GAP_SEC` từ `4.5s → 1.5s` cho Tier 1; thêm `extra_pause_sec` vào `synth_gemini_tts_wav()` (tránh reject duration guard khi batch có nghỉ đoạn); thêm `write_gemini_tts_cache_pcm()` ghi cache đĩa từng lượt `gtts-v5`.
  - `scripts/longform_vlog.py`: thêm `_split_batch_pcm_by_silence()` (Dynamic Programming trên thung lũng im lặng RMS + khóa kiểm tra tốc độ đọc & tỷ lệ thời lượng từng lượt); tiền tổng hợp **tối đa 6 lượt / 135 từ mỗi nhân vật trong 1 API call** (`"\n\n...\n\n"`), tự fail-soft về **Option A** (gọi theo cả `narration_block`, không xé lẻ từng câu) khi ranh giới không sạch; lưu cache riêng từng lượt để sửa 1 câu không tốn lại cả lô.
  - **Kiểm chứng:** live test 6 lượt thật `Leda` (`2026_yep_opswat`, 106 từ, 12 câu) → **1 API call / 13.01s**, cắt đúng 6/6 lượt (`Faster-Whisper small` + nghe thử trực tiếp `slice_1.wav`/`slice_6.wav`: 0 lọt tiếng, 0 mất chữ, giọng Sài Gòn tự nhiên); `104/104` `test_pipeline_smoke.py` OK, `13/13` `test_mcp_v2.py` OK.
- **`v116.2` (`d370a2f`, `4661f05`):**
  - **Chặn trượt giọng Bắc khi failover (`scripts/voice_engine.py`):** thêm `_build_gemini_tts_bracket_tag()` gắn tag `[Authentic Southern Vietnamese Saigon accent, ...]` cho `gemini-3.1-flash-tts-preview` (đã xác minh nghe thử sạch 0 leak), loại `gemini-2.5-flash-preview-tts` khỏi `_GEMINI_TTS_FAILOVER_MODELS`, sửa giới tính `Gacrux` → `female` (`15 Nữ / 15 Nam`), tăng cache lên `gtts-v5`.
  - **Vùng miền riêng cho từng nhân vật A/B/C/D (`longform_vlog.py`, `app.py`, `index.html`, `mcp_server/`):** thêm `secondary_voice_accent` & `DialogueGuest.voice_accent` (mặc định `""` = theo giọng A chung `voice_accent`), đồng bộ `previewSelectedVoice()` nghe thử đúng vùng miền từng nhân vật, `catalog.SAFE`, `managed.ENUMS`/`GUEST_PROPERTIES`, và `loadLongformClips()`.
  - **Sửa lỗi mất Brief sau khi lưu (`index.html`, `app.py`):** loại trừ `longform-topic-note`, `longform-title`, `short-story-note` khỏi bản nháp toàn cục `AUTO_MODAL_DRAFT_KEY`; `applyModalConfigToDom()` chỉ ghi ô Brief khi `cfg.product_note !== undefined` (tránh `_globalPipelineDefaults` xóa trống ô trước khi `/api/longform/state` tải xong); `saveModalProjectBrief('long')` hỏi xác nhận nếu sắp ghi đè Brief đã lưu bằng chuỗi rỗng; `saved_lf_cfg["product_note"]` giữ lại Brief cũ nếu job gửi lên rỗng.
  - **Kiểm chứng:** `node --check: ALL OK`, `103/103` `test_pipeline_smoke.py` OK, `13/13` `test_mcp_v2.py` OK, Playwright `1280×800`, `390×844`, `320×568` (`0` console errors, `0px` overflow cả 3 kích thước, `briefLen1=428 → Lưu Brief → poison draft rỗng → briefLen2=428`, A/B/C/D accent hiển thị đầy đủ).
- **`v116.1` (`2c4c20a`):** Khóa giới tính `MALE`/`FEMALE` & nhấn mạnh giọng Sài Gòn trong `_build_gemini_tts_style()` (`gtts-v4`). Hoàn tất render & kiểm tra `2026_yep_opswat` 4K (`VLOG_153s_16x9_4K_comedy_1798739493.mp4` + `VLOG_153s_9x16_4K_comedy_1798741605.mp4`, A/V lệch `≤0.003s`).
- **`v116` + `v117` (`795f95f`):** Mở rộng đủ 30 giọng Gemini chính thức (`voice_accent`, `/api/voice/preview`, nút `🔊`), thêm chọn sticker phản ứng theo từng video (`reaction_sticker_files` + `#auto-reaction-sticker-picker`), rút gọn ngăn `Ngữ cảnh` ở Kho Sticker.
- **`v115c` (`6fd28e6`):** Thay `virtual_girl_3d.jpg` phong cách búp bê 3D TikTok + shader má hồng/môi sứ trong `scripts/face_swap_3d.py`.
- **`v114.6` (`c202191`):** Truyền vùng miền qua `speechMetadata.style` cho `gemini-3.8*` (giữ nguyên `parts[0].text` thuần lời thoại, 0 prompt leak).

## Gemini API TTS-Only, Virtual 3D Character & Edge-TTS Hardening (`v111`–`v114` · 31/12/2026)

- **`v114` (`ac1fec7` — Gemini API chỉ dùng TTS + 8 giọng Việt đa nhân vật):**
  - `scripts/voice_engine.py`: thêm `GEMINI_TTS_DEFAULT_MODEL` (`gemini-2.5-flash-preview-tts`), `GEMINI_TTS_ALLOWED_MODELS`, `GEMINI_TTS_VOICE_CATALOG` (4 nữ: `Kore`, `Aoede`, `Leda`, `Zephyr`; 4 nam: `Puck`, `Fenrir`, `Charon`, `Orus`), `get_gemini_tts_config()` tách biệt 100% (chỉ đọc `gemini_tts_api_key` / `GEMINI_TTS_API_KEY`, bỏ qua `gemini_api_key`), `synth_gemini_tts_wav()` (cache WAV SHA-1, header `x-goog-api-key`, decode PCM L16 24kHz mono, retry backoff), hỗ trợ cả clip ngắn (`--tts-engine gemini_tts`). `list_free_voice_catalog()` trả 10 giọng (2 Edge + 8 Gemini, 0 F5/Piper).
  - `scripts/longform_vlog.py`: nối `s_engine == "gemini_tts"` vào `_synth_one_sentence()`; lỗi/thiếu key chỉ fallback Edge-TTS cùng giới (không rơi về F5/Piper).
  - `scripts/webapp/app.py`: thêm `gemini_tts_api_key` & `gemini_tts_model` (che key ở `get_public_config()`), thêm `POST /api/ai/test-gemini-tts`.
  - `scripts/webapp/static/index.html`: thêm mục `<details id="ai-gemini-tts-settings">` trong `#ai-settings-modal` (ô nhập key, chọn model, kiểm tra giọng, xóa key, làm mới `loadVoiceCatalog()` khi lưu).
- **`v113.1` (`f0b31d2` — Vá ổn định Edge-TTS 7.4.3):**
  - Nâng `edge-tts` lên `7.4.3`, thêm kết nối IPv4 (`TCPConnector(family=socket.AF_INET)` đóng sạch sau mỗi lượt), `max_retries=2`, `retry_delay=1.5`, cache WAV bền vững `tiktok_openreel_edge_tts_cache` (tối đa 600 file) và backoff chống `ConnectionClosedBeforeAudio`.
- **`v113` (`e63ba47` — Nhân vật ảo 3D cách điệu + sửa chồng lấn AE/PhotoCard/Subtitle):**
  - Thay cặp chân dung thật bằng 2 model 3D idol cách điệu (`virtual_girl_3d.jpg`, `virtual_boy_3d.jpg`) trong `scripts/webapp/static/face_models/`.
  - `scripts/face_swap_3d.py`: shader da sứ `_apply_virtual_character_shader()` bảo vệ vùng mắt/lông mi/mày (`eye_protect`), giảm `_soft_color_match` còn `0.28`.
  - `scripts/longform_vlog.py`: `_ae_blocked` tính trước `_pc_reserved ±0.30s` tránh Photo Card đè mặt trong AE Popout; tăng `ui_v` cho `VlogSubjectPopout` (`10`) & `VlogAeFilmFreeze` (`3`), đẩy dải pill `headBlocksTop` lên `bottom: '27%'` ở 9:16.
- **`v112` (`1f310b8`):** Tắt mặc định `VlogAe3DPropBadge` trong vlog dài (`enable_3d_props=False`).
- **`v111` / `v111.1` (`b34b1d0`, `41814f1`):** Khôi phục engine `inswapper_128` bám biểu cảm 3D (có guard góc nghiêng `yaw_asym > 0.72`), giữ khóa giọng `v109` & giao diện `v110`.
- **Kiểm chứng:** `101/101` smoke tests PASS, `tsc --noEmit` exit `0`, `INLINE JS CHECK (3 blocks): OK`, `v112` YEP (`16:9` + `9:16` 4K, A/V `0.004s`) & `v113.1` Trà Vinh (`9:16` 4K, 32 cảnh `balanced`, A/V `0.006s`, `0` fallback F5).

## Obsidian Pro-Studio UI, Nano Banana 3, Avatar Mask & Khóa 2 Giọng Edge-TTS (`v108`–`v110` · 30/12/2026)

- **`v110` (`Obsidian Pro-Studio UI + Nano Banana 3`):**
  - Tạo 3 tài nguyên cục bộ bằng Nano Banana 3 trong `scripts/webapp/static/ui/`: `studio_mark.png` (`512×512`), `studio_bg_ambient.jpg` (`1920×1080`), `empty_studio_reel.png` (`512×512`).
  - Nâng cấp toàn hệ thống CSS trong `scripts/webapp/static/index.html` (`#v110-obsidian-studio`): canvas `#08090d` + nền ambient cực dịu, panel `#0e1017`, card `#13161f`, viền mảnh `rgba(255,255,255,0.075)`, specular highlight cạnh trên, ghép font `Plus Jakarta Sans` + `JetBrains Mono` (`tabular-nums`), giảm viền cầu vồng ở pill trạng thái, tab active kính chuyển sắc emerald-champagne, nút `#channel-profile-modal` emerald đồng bộ + cuộn an toàn ở `320×568`. Cập nhật `DESIGN.md`.
  - Sửa lỗi bóng đổ cứng RGB trong `_render_pwa_icon_png` (`scripts/webapp/app.py`): alpha-composite lớp bóng mờ RGBA trước khi chuyển sang RGB.
- **`v109` (`3363eb2` — Mặt nạ Avatar giữ tóc thật + Khóa 2 giọng chuẩn):**
  - Xóa sạch toàn bộ model cũ (`real_girl_korean`, `real_boy_korean`, 16 model cartoon cũ); chỉ giữ **2 mặt Facebook Avatar** người dùng gửi (`fb_avatar_girl.jpg`, `fb_avatar_boy.jpg`).
  - `scripts/face_swap_3d.py`: thay `inswapper_128` ONNX bằng **mặt nạ oval viền mềm căn 5 điểm mốc YuNet** (giữ nguyên 100% tóc thật, kính, áo; lọc góc nghiêng `yaw_asym > 0.56` fallback emoji/mờ).
  - `scripts/voice_engine.py` & `scripts/longform_vlog.py`: khóa `list_free_voice_catalog()` chỉ còn đúng **2 giọng Edge-TTS** (`edge_hoaimy_koc`, `edge_namminh_review`), bỏ hoàn toàn cầu dao tự fallback sang F5-TTS Local / Piper, tăng retry lên `5 + 1 neutral`.
  - `scripts/webapp/app.py`: cập nhật `segment_progress` từng cảnh (`1/57, 2/57...`) thay vì mỗi 10 cảnh.
- **`v108.1` (`ce6cb60`):** Sửa nghẽn CPU SCRFD (`enable_tilt_recovery: bool = False`, chỉ chạy CLAHE/tilt khi pass chính trượt; đảo YuNet-first trên ROI crop ở `face_swap_3d.py`).
- **`v107.1` (`5208a8b`):** Chặn `POST /api/system/update` reset ngược commit local-ahead về `origin/main`.

## MCP 2.12 · 28/12/2026

- `propose_production_plan(goal="viral_60s_hook")` áp preset Vlog của dashboard cho một project hoặc cả lô, giữ tỷ lệ và chất lượng theo thiết lập. Cần quyền Projects và Assets để đề xuất. `disable_photo_cards` chỉ điều khiển hiển thị thẻ ảnh cho job, không ghi lại album. `preview_production` phân biệt close_total, soft_target và auto_fit. Vẫn dùng worker local và chính sách duyệt cũ.
- `get_app_knowledge(topic="mobile")` cần Control và History, trả trạng thái cấu hình HTTPS và thông báo, không trả địa chỉ người nhận, khóa hay đường dẫn chứng chỉ. Không gửi thử. Làm mới danh sách công cụ sau khi app đã nạp mã. Kiểm tra phiên bản bằng get_app_overview và schema, không dựa vào số tool.

## MCP 2.11 · 27/12/2026

- Khi có note, cả hai phương án của propose_production_plan giữ creative_brief. Với lô đã chốt, gửi jobs_payload và config_digest lần lượt vào jobs và expected_config_digest của start_batch_production. Kiểm tra skipped và cảnh báo trước khi chạy. Client cũ vẫn có thể bỏ qua mã đối chiếu.

- `scripts/webapp/app.py` dùng chung `_prepare_pipeline_jobs` và `_enqueue_pipeline_requests` cho dashboard và lô MCP. Kiểm tra toàn bộ lô trước khi thêm, ghi hàng đợi một lần, giữ trạng thái tạm dừng. Phần hàm dùng chung đã vào lịch sử trong đợt cập nhật Vlog v61–62. Không tách riêng adapter sang bản app thiếu helper.
- `get_app_knowledge` có chủ đề voices, characters, music theo quyền projects + assets. Chỉ trả metadata cho phép. Có thể chọn Flash-Cut, hook, mức icon, lớp phủ, HUD, tắt giọng và âm lượng nhạc số. `get_output_config(copy_options=true)` lấy các tùy chọn Native từ requested_config, không sao chép nguồn, brief, quyền riêng tư hay khóa kịch bản.
- Dùng `preview_production(compact=true)`, rồi truyền config_digest vào expected_config_digest khi chạy. Nếu cấu hình hoặc dấu vết nguồn đổi thì xem trước lại. Theo dõi jobs qua get_job_status, get_queue. Làm mới danh sách công cụ trong ChatGPT để nhận schema mới. Giữ nguyên quyền, phê duyệt, retry và worker local.
- Kiểm thử bằng fixture trong test_mcp21, test_mcp_v2, test_mcp_server, test_pipeline_smoke và test_pipeline_state_recovery. Không chạy lệnh ghi vào project sản xuất để thử MCP.

> **Mục đích:** File trạng thái dùng chung 2 chiều để bất kỳ phiên làm việc mới nào trên **OpenAI Codex** hoặc **Google Antigravity** đều nắm ngay hiện trạng kỹ thuật mà không cần đọc lại toàn bộ mã nguồn hay lịch sử Git.
> **Cập nhật lần cuối:** 2026-12-29 · **Tăng Tốc Batch Remotion + Song Song Alignment + Tinh Giảm Modal + PWA Header Đồng Màu (`cue_version: 96`)**: Tạo `remotion_studio/scripts/batch_render.mjs` tái dùng 1 trình duyệt Chromium duy nhất cho toàn bộ overlay (bỏ ~50 lần cold-start), tự dọn rác `_ae_popouts_tmp`/>12h & `_render_resume_cache`/>24h; chạy song song `ThreadPoolExecutor(max_workers=2)` cho các lô `Căn lời theo cảnh` ở Bước 2; thêm `#auto-fx-tier` 1 chạm trong `#auto-pipeline-modal` (giữ nguyên toàn bộ ID cũ); đồng bộ `body > header`, `#pwa-status-bar-shield` và dải tab `.mobile-scroll-row` về cùng nền `#09090b` (0% ảnh hưởng PC).

---

## Batch Remotion, Song Song Alignment, Tinh Giảm UI & PWA Header (`cue_version: 96`)

- `remotion_studio/scripts/batch_render.mjs` & `scripts/longform_vlog.py`: render hàng loạt overlay trong 1 phiên Chromium (`openBrowser` + `renderMedia`, tách riêng nhóm `--gl=angle` cho `VlogAe3DPropBadge`), tự fallback về `npx remotion render` nếu overlay nào hụt; tự dọn cache cũ `_ae_popouts_tmp` (>12h) và `_render_resume_cache` (>24h).
- `scripts/narration_alignment.py`: chạy song song `ThreadPoolExecutor(max_workers=2)` cho các lô `call_vision` khi có ≥2 lô chương.
- `scripts/webapp/static/index.html` & `DESIGN.md`: thêm `#auto-fx-tier` (`minimal` / `balanced` / `viral`) & `applyAutoFxTier()`; đồng màu liền mạch `#09090b` cho header + thanh tab PWA standalone (xóa đường phân cách dưới Dynamic Island, 0% tác động PC).
- `scripts/webapp/app.py` & `scripts/test_pipeline_smoke.py`: tăng `cue_version: 95 → 96` & thêm `test_v96_batch_remotion_parallel_align_pwa_header_and_fx_tier`.

---

## Pillarbox ROI, Bộ Lọc Nền Mờ & Hook/Voice Snap (`cue_version: 95`)

- `scripts/face_privacy.py`: tính `lap_var` (Laplacian variance) cho mỗi box khuôn mặt trong `_FaceEngine.detect_and_embed()`; thêm `active_roi_norm` vào `_build_masked_frame_boxes()` & `apply_face_privacy_to_clip()` để loại bỏ detection ngoài khung hình chính; trong `blur_all`, bỏ qua track nền mờ/nhỏ không khớp `selected_ids`/`face_overrides` (`lap_var < 28.0` hoặc quá nhỏ/mờ).
- `scripts/longform_vlog.py`: tự tính `seg_active_roi` cho clip dọc đặt trong khung ngang `16:9` (`layout_mode in ("auto", "fit")`); nâng `_expand_underdense_script()` lên `0.90`; nén `min_gap = 0.13` trong `tight_mode`; bổ sung năng lượng `strong`/`excited` cho hook mở màn Ch0 & Ch1 câu 1; thêm quy tắc câu ngắn sắc `7–14 từ` trong `_punch_up_comedy_script()`.
- `scripts/webapp/app.py` & `scripts/test_pipeline_smoke.py`: tăng `cue_version: 94 → 95` & thêm `test_v95_sharpness_gate_pillarbox_roi_and_voice_snap`.

---

## Hook Master Script, Expressive Voice 2.0, Typo v2 Priority & Social Publisher (`cue_version: 94`)

- `scripts/longform_vlog.py`: sửa lỗi `offset_ratio` nhảy ngược trong `_punch_up_comedy_script()`; thêm **OPEN-LOOP RETENTION ARCHITECTURE (v94)** & mở rộng `_punchup_vibes`; nén gap `0.62x` thử lại đặt 2 câu kết chương cuối; mở rộng `_EMOTION_PROSODY_MAP` & vi động học theo `delivery`/`punch_zoom`; đưa `VlogAeTypoKineticSub` (`ui_v: 2`, tối đa 3 lần trên clip ≥60s) và `VlogAe3DPropBadge` chạy ngay sau intro (trước vòng lặp cutout cũ); cập nhật log `[AE Motion v94]`.
- `remotion_studio/src/templates/vlog/VlogAeMiHuBrandIntro.tsx`: khi `showBrandMark === true`, cả 2 mode chỉ hiện chữ ký góc trên trái `mihustudio` chữ thường mảnh không nền pill (`ui_v: 5`).
- `scripts/social_publisher.py` & `scripts/webapp/app.py`: nền tảng YouTube Data API v3 resumable upload (`private`) & TikTok Content Posting API v2 inbox draft (`SELF_ONLY`) dùng `httpx`, kèm `GET /api/publish/status` & `POST /api/publish/preview-package` (không lộ secret); tăng `cue_version: 93 → 94`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 94` & `[AE Motion v94]`, thêm `test_v94_hook_voice_typo_priority_and_social_publisher` (79/79 PASS, `tsc --noEmit` 0 lỗi).

---

## Story-Logic Engine, Ảnh Bìa Điện Ảnh & Công Tắc MiHu (`cue_version: 93`)

- `scripts/longform_vlog.py`: thêm `story_spine` & **STORY-LOGIC ENGINE v93** vào prompt tạo kịch bản + giữ mạch nhân–quả trong `_punch_up_comedy_script()`; hỗ trợ `show_mihu_brand` (`bool`, mặc định `False`) và tự bật ảnh bìa điện ảnh sạch khi có thẻ ảnh `use_as_cover: True` (khóa luôn `card_blocked` 0..2.6s tránh đè sticker người nói).
- `remotion_studio/src/templates/vlog/{types.ts,VlogAeMiHuBrandIntro.tsx}`: xóa hoàn toàn `ThreeCanvasStage`/cube xoay, chuyển sang typography điện ảnh tối giản `Oswald` + `Be Vietnam Pro` + ảnh team sắc nét không viền đen + prop `showBrandMark`.
- `scripts/webapp/app.py` & `scripts/webapp/static/index.html`: thêm `show_mihu_brand` + checkbox `#chk-show-mihu-brand` trong `#wrap-overview-opts`; tăng `cue_version: 92 → 93`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 93` & thêm `test_v93_story_logic_spine_luxury_cover_and_mihu_toggle`.

---

## Hiệu Ứng AutoSub Typo v2 (`cue_version: 92`)

- `remotion_studio/src/templates/vlog/VlogAeTypoKineticSub.tsx` + `types.ts` + `Root.tsx`: phối font `Oswald`/`Anton` (in hoa dày) + `Dancing Script` (chữ viết tay nghiêng bay) + `Be Vietnam Pro` (editorial sạch) với 3 biến thể `stacked_script`, `script_editorial`, `minimal_pop`.
- `scripts/longform_vlog.py`: tự chọn 2 câu thoại quanh mốc `24%` & `62%` ở khe trống AE để bung `VlogAeTypoKineticSub`; log `[AE Motion v92]`.
- `scripts/webapp/app.py` & `scripts/test_pipeline_smoke.py`: tăng `cue_version: 91 → 92` & thêm `test_v92_autosub_typo_v2_kinetic_typography`.

---

## Ảnh Bìa Đầu Clip (`use_as_cover`) Cho Frame 0 & Intro 3D MiHu (`cue_version: 91`)

- `remotion_studio/src/templates/vlog/{types.ts,VlogAeMiHuBrandIntro.tsx}`: thêm `coverPhotoSrc`; ở 9:16 hiển thị ảnh ngang nguyên vẹn `objectFit: 'contain'` trên nền blur + dải tiêu đề & khối 3D `MiHu` ở đáy (không che mặt, không cắt người hai bên); ở 16:9 phủ toàn khung sáng rõ ngay từ Frame 0.
- `scripts/longform_vlog.py`: tự tìm thẻ ảnh `use_as_cover: True` trong `photo_cards`, copy sang `_ae_popouts_tmp` và truyền `coverPhotoSrc` vào `VlogAeMiHuBrandIntro` (`ui_v: 3`).
- `scripts/webapp/app.py` & `scripts/webapp/static/index.html`: hỗ trợ chuẩn hóa `use_as_cover` trong `_normalize_photo_cards()`, thêm checkbox `⭐ Ảnh bìa đầu clip (Preview Frame 0)` (loại trừ lẫn nhau giữa các thẻ ảnh); tăng `cue_version: 90 → 91`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 91` & thêm `test_v91_hero_cover_photo_frame0_mihu_intro`.

---

## Siêu Nâng Cấp ByteTrack + Kalman (MIT) Cho Che Mặt, Che Biển Số & AE (`cue_version: 90`)

- `scripts/bytetrack_kalman.py`: 8-state `KalmanBoxFilter` (giảm chấn vận tốc khi khuất) + `link_detections_bytetrack()` (Hungarian Stage-1 `high_thresh` + Stage-2 rescue `low_thresh` không tạo false-positive). **Pháp lý:** 100% mã viết mới MIT, chỉ dùng `numpy` + `scipy` (BSD-3), không dùng GPL.
- `scripts/face_privacy.py`: `_PlateEngine` tách `_detect_single()` + 3 lượt (`bw>=15, bh>=9, ar>=0.92` cho biển 2 dòng VN, CLAHE khi `conf<=0.36`, ROI 65% đáy khi cảnh rộng); tích hợp ByteTrack vào cả `_build_masked_frame_boxes()` và `_build_plate_frame_boxes()`; `mask_single_rgb_frame_for_project()` kế thừa thêm `_apply_plate_mask()` (có guard tránh đè mặt).
- `scripts/ae_motion_fx.py`: `_detect_faces_yunet()` kế thừa CLAHE fallback; `track_face_callout_keyframes()` kế thừa ByteTrack chọn track chính dài & lớn nhất (không nhảy mặt).
- `scripts/webapp/app.py`: tăng `cue_version: 89 → 90`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 90` & thêm `test_v90_bytetrack_kalman_plate_ae_inheritance_and_effect_tracking`.

---

## Che TẤT CẢ Mặt (`blur_all`), Detect Đa Lượt & Giờ Lỗi Trên Cần Xử Lý (`cue_version: 89`)

- `scripts/face_privacy.py`: cho phép `mode="blur_all"` trong `normalize_face_config()`, `_build_masked_frame_boxes()` (hạ ngưỡng đơn khung lên `0.54`, giữ `face_overrides` theo từng người & che mặc định các mặt còn lại) và `mask_single_rgb_frame_for_project()`; nâng `_FaceEngine.detect_and_embed()` luôn chạy & gộp pass CLAHE + fallback `1.35×` cho cảnh rộng/ngược sáng.
- `scripts/webapp/static/index.html`: thêm `<option value="blur_all">` vào `#face-blur-mode` & `#tab1-face-mode`; hiển thị nhãn giờ `🕒 HH:MM · DD/MM` trên mọi thẻ `⚠ Cần xử lý`.
- `scripts/longform_vlog.py`: dùng `_clip_words(..., 42).upper()` cho headline của `VlogAeMiHuBrandIntro` để không cắt cụt tiêu đề dài.
- `scripts/webapp/app.py`: tăng `cue_version: 88 → 89`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 89` & thêm `test_v89_blur_all_multi_pass_face_detect_and_attention_timestamp`.

---

## Chống Chồng Intro 3D MiHu/AE & Đồng Bộ Punchline Thoại Cho Prop 3D (`cue_version: 88`)

- `scripts/longform_vlog.py`: thêm điều kiện `not in ("ae_hook_intro", "mihu_brand_intro")` khi render `VlogHookTitle`; thêm `_extract_3d_prop_punchline(caption_sentences, target_t, fallback_lbl)` cho `VlogAe3DPropBadge`; tăng `ui_v: 2` trên 2 comp 3D; log `[AE Motion v88]`.
- `scripts/webapp/app.py`: tăng `cue_version: 87 → 88`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 88` & `[AE Motion v88]`, thêm `test_v88_no_double_intro_and_3d_punchline_sync`.

---

## Đại Nâng Cấp Three.js 3D, Intro MiHu, AI Showrunner 3.0, Clip Ngắn & PWA (`cue_version: 87`)

- `remotion_studio/src/three/{ThreeCanvasStage.tsx,ModelLibrary3D.tsx}` + `remotion_studio/src/templates/vlog/{VlogAeMiHuBrandIntro.tsx,VlogAe3DPropBadge.tsx}` + `types.ts` + `Root.tsx`: Stage WebGL đồng bộ frame Remotion (ACESFilmic + 3-point PBR + SVG fallback), 8 model 3D (`mihu_emblem`, `plot_twist_bolt`, `gold_trophy`, `cinema_clapper`, `cyber_mascot`, `deal_bag_3d`, `heart_fire_burst`, `mystery_loupe`), hỗ trợ `externalModelImgSrc` nhận sprite/cutout từ dự án model ngoài. Đã verify render thật bằng `--gl=angle` (`mihu_intro_v2.png`, `prop_3d_v2.png`).
- `scripts/longform_vlog.py`: Nâng cấp toàn bộ `VIBE_STORY_ARCS` & `vibe_dna` sang Plot-Twist + duyên hài tự nhiên; nâng `ai_auto_director` lên **AI SHOWRUNNER 3.0** (kịch bản twist/callback, nhịp phân vai, cảm xúc giọng, BGM/SFX, 3D/AE); hỗ trợ `overview_mode="mihu_brand_intro"` + 1–2× `VlogAe3DPropBadge` ở khe trống AE + `--gl=angle`; log `[AE Motion v87]`.
- `scripts/prepare_clips.py`, `scripts/remotion_renderer.py`, `remotion_studio/src/{types.ts,TikTokComposition.tsx}`, `scripts/webapp/app.py`: Nâng cấp clip ngắn (`--face-privacy-json`, `privacy_v3` cache key gồm `face_model` + `face_overrides`, HDR Hable tonemap, Studio Voice Master AF `-14 LUFS`, `mihuBrandIntro`, `threeDProps`, `--gl=angle`, prompt Plot-Twist/3D/SFX); tăng `cue_version: 86 → 87`.
- `scripts/webapp/static/{manifest.webmanifest,index.html}` & `DESIGN.md`: Đồng bộ `theme-color: #09090b`, thêm `scroll-snap` + fade cạnh phải cho `.mobile-scroll-row` trên iPhone, thống nhất `#pwa-bottom-nav` active màu emerald (0% ảnh hưởng PC), thêm `<option value="mihu_brand_intro">` vào `#longform-overview-mode`.
- `scripts/test_pipeline_smoke.py`: Cập nhật assert `cue_version: 87`, `[AE Motion v87]`, `test_v72`/`test_v85`, và thêm `test_v87_threejs_3d_mihu_intro_vibes_short_tech_and_pwa_sync`.

---

## 4 Hiệu Ứng AE Pro Mới & Strict AE Face Masking (`cue_version: 86`)

- `remotion_studio/src/templates/vlog/{VlogAeRippedPaperCutout.tsx,VlogAeNeonCyberHud.tsx,VlogAeVHSRewindFreeze.tsx,VlogAeTriptychSlam.tsx}` + `types.ts` + `Root.tsx`: 4 hiệu ứng AE mới có `faceCy`/`headBlocksTop` né đầu.
- `scripts/face_privacy.py`: thêm `strict_privacy: bool = True` & `score_threshold=0.36` trong `mask_single_rgb_frame_for_project()` để khóa mặt nghiêng người đã chọn mà không chạm người không chọn.
- `scripts/longform_vlog.py`: xoay vòng 8 kiểu cutout theo seed vibe/title, thêm 1× `VlogAeTriptychSlam`, tự kích hoạt `_ae_fp_on` khi `faces.json` tồn tại; log `[AE Motion v86]`.
- `scripts/webapp/app.py`: tăng `cue_version: 85 → 86`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 86` & `[AE Motion v86]`, thêm `test_v86_4_new_ae_styles_vibe_shuffle_and_strict_ae_face_mask`.

---

## Tổng Kiểm Tra Vibe & Khóa Chính Xác Che Mặt (`cue_version: 85`)

- `scripts/ae_motion_fx.py`: thay `_POPOUT_VIBES` (9 vibe) bằng `_NO_POPOUT_VIBES = {"retro_nostalgia", "cinematic_deep", "docu_natgeo"}`; thêm `allow_any_vibe=False`.
- `scripts/longform_vlog.py`: truyền `tight_budget_eff = tight_pacing or eff_pacing in ("nonstop","turbo")` vào `flexible_budget()`; mở khóa AE cho cả `sticker_density="normal"` (scaled cap 3) và `ae_hook_intro` dù tắt sticker; log `[AE Motion v85]`.
- `scripts/face_privacy.py`: thêm **Opposite-Group Margin Guard** vào `_match_cluster_id()`, nâng `match_thresh=0.30` (ONNX) ở cả video và AE stills, siết đồng thuận track lên `60%`.
- `scripts/webapp/app.py`: tăng `cue_version: 84 → 85`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 85` & `[AE Motion v85]`, thêm `test_v85_vibe_modernization_and_precision_face_margin_guard`.

---

## Khóa Mật Độ Thoại Punch-Up & Density Guard (`cue_version: 84`)

- `scripts/longform_vlog.py`: thay rule cứng `7–9 lượt/chương` trong `_punch_up_comedy_script()` bằng khóa động theo đúng số lượt/từ của bản nháp, nới slice `raw_blks[:max(24, len(orig_blocks)+6)]`, giữ chương gốc nếu AI cắt `< 85%` số từ hoặc hụt `> 1` lượt; thêm `_expand_underdense_script()` tự bù chương thưa `< 82% target_words` cho `nonstop`/`turbo` (`+density`).
- `scripts/webapp/app.py`: tăng `cue_version: 83 → 84`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 84` và thêm `test_v84_punchup_density_lock_and_underdense_expander`.

---

## Che Mặt Chống Rớt, Khóa Rò Rỉ AE & 10 Model 3D (`cue_version: 83`)

- `scripts/webapp/static/face_models/*.jpg` + `scripts/face_swap_3d.py`: thêm 6 model mới (`pixar_girl_kpop`, `pixar_girl_princess`, `pixar_girl_sporty`, `anime_girl_soft`, `pixar_boy_prince`, `anime_boy_cool`) → tổng **10 model** (đã verify ArcFace `(1, 512)`); thêm CLAHE fallback landmark, nới profile `0.11`, unsharp mask nhẹ.
- `scripts/face_privacy.py`: `VALID_FACE_MODELS` 10 model; CLAHE fallback trong `_FaceEngine.detect_and_embed()`; quét `960px`, `step=2`, `score_threshold=0.44`, `match_thresh=0.27`; **Sticky Whole-Track Consensus** + **Forward-Backward EMA**; thêm `mask_single_rgb_frame_for_project()`.
- `scripts/ae_motion_fx.py`, `scripts/longform_vlog.py`, `scripts/webapp/app.py`: nối `face_mask_fn` vào `extract_subject_popout_assets()`, truyền `project_root`/`face_privacy_cfg` vào `render_vlog_remotion_overlays()`, thêm `face_privacy_ae` vào `ov_sig_obj`; tăng `cue_version: 82 → 83`.
- `scripts/webapp/static/index.html`: đồng bộ đủ 10 model vào `#face-blur-model`, `#tab1-face-model`, `#modal-face-brush`, `#tab1-face-brush`, và `_ovOpts`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 83` & `[AE Motion v83]`, thêm `test_v83_ae_face_privacy_anti_drop_tracking_and_10_models`.

---

## Vá Chữ Bị Đầu Che, 3 Hiệu Ứng AE Mới & Intro AE Siêu Hook (`cue_version: 82`)

- `remotion_studio/src/templates/vlog/{types.ts,VlogSubjectPopout.tsx,VlogAeMagazineCover.tsx,VlogAeFilmFreeze.tsx,VlogAeSplitCutout.tsx}`: thêm prop `faceCy`/`faceCx`; khi đầu nhân vật nằm cao (`headBlocksTop`), tự hạ chữ đọc chính lên lớp trước (`zIndex: 5`) trong dải nền tương phản cao thay vì bị che sau đầu.
- `remotion_studio/src/templates/vlog/{VlogAePolaroidScatter.tsx,VlogAeGlitchWhipTitle.tsx,VlogAeHookIntro.tsx}` + `Root.tsx`: 3 hiệu ứng AE mới (Polaroid viền trắng đáy có băng keo, Glitch Whip-Pan không cần mặt, và Intro 3 nhịp Flash Montage → Hero Cutout → Whip-Zoom).
- `scripts/ae_motion_fx.py`: mở rộng `_is_hdr_video()` thêm `color_space`, `codec_tag_string` (`dvhe`/`dvh1`).
- `scripts/longform_vlog.py`: xoay vòng 5 kiểu cutout (thêm `polaroid_scatter`, truyền `faceCy`/`faceCx`, bump `ui_v`), thêm 1× `VlogAeGlitchWhipTitle`, thêm render `VlogAeHookIntro` khi `overview_mode == "ae_hook_intro"`, cá nhân hóa `_stat_specs` theo vibe; log `[AE Motion v82]`.
- `scripts/webapp/static/index.html` & `scripts/webapp/app.py`: thêm `<option value="ae_hook_intro">` vào `#longform-overview-mode`; tăng `cue_version: 81 → 82`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 82` và thêm `test_ae_head_safe_new_styles_and_hook_intro_v82`.

---

## Zero-Conflict Fit + AI Đạo diễn tự phân vai 2.0 + Đồng bộ nhịp cắt (`cue_version: 81`)

- `scripts/narration_coverage.py`: `schedule_dense(..., allow_squeeze=True)` dùng `turn_gap = 0.08` khi `crowded` và cứu câu bị `rejected` hụt khe `<= 22%` bằng nén nhẹ `<= 1.22x`.
- `scripts/vlog_cuts.py`: `shot_seconds("linked", profile)` tự kẹp `<= 2.5s` khi `pacing_preset` là `nonstop` hoặc `turbo`.
- `scripts/longform_vlog.py`: thêm `ai_auto_director` Showrunner 2.0 prompt; mở khóa `ai_auto` dùng chung `dialogue_guests`, `turn_gap`, `micro-overlap 0.15s` và `visual_highlight`; áp `_atempo_pcm_24k` + co giãn `sent_offsets` khi câu bị nén khe.
- `scripts/webapp/app.py`: truyền `dialogue_mode=in ("dialogue","ai_auto")` và `ai_auto_director=(== "ai_auto")` ở cả 2 điểm gọi `generate_longform_chapter_script()`; tăng `cue_version: 80 → 81`.
- `scripts/webapp/static/index.html`: gọn `#auto-dual-voice-mode` còn 2 lựa chọn (`dialogue` mặc định & `ai_auto`), chuẩn hóa config cũ sang `dialogue` trên UI nhưng giữ nhãn lịch sử trong `dualModeMap`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 81` và thêm `test_zero_conflict_squeeze_ai_auto_director_and_cut_sync_v81`.

---

## Chọn Kiểu Che Riêng Từng Người (`face_overrides`) & Vá `_apply_plate_mask` (`cue_version: 80`)

- `scripts/face_privacy.py`: thêm `face_overrides` vào `DEFAULT_FACE_PRIVACY_CONFIG` & `normalize_face_config()`; `_build_masked_frame_boxes()` xuất 7-tuple `(x1, y1, x2, y2, icon_id, seg_style, seg_model)` theo từng `dom_cid`; `_apply_roi_mask()` áp đúng kiểu/model/icon riêng trong cùng một khung hình; nối `face_blur_overrides` trong `apply_face_privacy_to_clip()`; xóa nhánh `if style == "ai_face_3d":` thừa trong `_apply_plate_mask()`.
- `scripts/webapp/app.py`: thêm `face_blur_overrides` vào `OneClickPipelineReq`, `_req_face_privacy_dict()`, `lf_meta`, `_req_for_project()`, `load-config`; thêm `face_model` & `face_overrides` vào `FacePrivacyConfigReq` & `api_face_privacy_config()`; tăng `cue_version: 79 → 80`.
- `scripts/webapp/static/index.html`: thêm `state.currentFaceBlurOverrides`, `_faceOverrideToSelectVal()`, `setFacePersonOverride()`; nâng cấp `_buildFaceGridHtml()` hiển thị `<select>` chọn kiểu che riêng ngay dưới thẻ mỗi người đang bị che (Modal Auto & Tab 1).
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 80` và thêm `test_per_person_face_overrides_and_plate_mask_v80`.

---

## Vá Nhịp Cắt `cut_pace="fast"` & Trần `must_keep_golden` (`cue_version: 79`)

- `scripts/longform_vlog.py`: trong `build_longform_timeline_plan()`, tính `shot_step` trước vòng lặp `working_clips`, đổi sàn `alloc_dur` từ cứng `3.5s` sang `min_alloc = max(1.75, min(3.5, round(shot_step * 0.84, 2)))`, hạ `min_shot`/`max_shot`/ngưỡng tách `n_shots`/`min_clip_sec` khi `shot_step <= 2.6`; giới hạn `must_keep_golden` tối đa `<= 7.5s` khi `eff_target <= 125.0`.
- `scripts/webapp/app.py`: tăng `cue_version: 78 → 79`.
- `scripts/test_pipeline_smoke.py`: cập nhật assert `cue_version: 79` và thêm `test_fast_cut_pace_and_golden_cap_v79`.

---

## Thay Mặt Model 3D / AI (`ai_face_3d`) + Vá HDR AE + Vá Tên `by_chapter` (`cue_version: 78`)

- `scripts/face_swap_3d.py` + `scripts/webapp/static/face_models/*.jpg`: engine thay mặt ONNX local + 4 mẫu 3D (`512×512`). Model weights (`inswapper_128_fp16.onnx`, `w600k_r50.onnx`, `emap.npy`, `source_emb_*.npy`) đặt tại `03_voice_clone/model/face_swap/` (không commit).
- `scripts/face_privacy.py`, `scripts/webapp/app.py`, `scripts/webapp/static/index.html`: hỗ trợ `style="ai_face_3d"` và `face_model` xuyên suốt `config`, UI Modal, Tab 1, `req` và queue; tăng `cue_version: 77 → 78`.
- `scripts/ae_motion_fx.py`: `_is_hdr_video()` + `_read_video_frame_rgb_hdr_ffmpeg()` (`tonemap=hable` → `bt709`).
- `scripts/longform_vlog.py`: `render_vlog_remotion_overlays()` đọc `vd.get("speaker_a_name")` / `chapter_script.get("speaker_a_name")` trước fallback `"Dẫn A/B"`.

---

## Vá Tải & Lưu Video Trên iPhone Standalone PWA

- `scripts/webapp/static/index.html`: thêm `_isIosStandalonePwa()`, `_openInExternalSafari()`, `_showPwaShareReadyBar()` và cập nhật `triggerFileDownload()` + `shareOrSaveVideoMobile()` (PC/Safari thường giữ nguyên 100%).
- Mở rộng `test_pwa_manifest_sw_and_clean_modal_header` trong `scripts/test_pipeline_smoke.py`.

---

## Vá Safe-Area Toàn Bộ Modal PWA Trên iPhone 17 Pro Max

- `scripts/webapp/static/index.html`: thêm `#pwa-status-bar-shield`, rule safe-area chung cho `.fixed.inset-0`, `.fixed.inset-0 > div`, `dialog[open]` chỉ trong `html.pwa-standalone` / `@media (display-mode: standalone) and (max-width: 767px)`; xếp dọc tiêu đề + pill project trong header `#auto-pipeline-modal` trên mobile.
- Cập nhật `DESIGN.md` và mở rộng `test_pwa_manifest_sw_and_clean_modal_header` trong `scripts/test_pipeline_smoke.py`.

---

## HTTPS Nội Bộ (`8443` song song `8000`) + Thông Báo Đẩy iPhone (`ntfy` / Telegram)

- `scripts/local_https.py`: `ensure_local_https_certs()`, `get_local_https_status()`, `run_dual_server()` (`--init` / `--serve`).
- `scripts/webapp/app.py`: `_send_mobile_notification()`, `_notify_job_status_async()` (gọi trong `_record_job_history_event()`), các endpoint `/api/system/https-root-ca`, `/api/system/https-init`, `/api/system/notifications` (`GET`/`POST`/`test`), mở rộng `/api/system/network-status` thêm `local_https`.
- `scripts/webapp/static/index.html`: thêm 2 thẻ **HTTPS Nội Bộ** và **Thông Báo Về iPhone** trong `#remote-access-modal`.

---

## Mobile PWA (0% ảnh hưởng PC) + Dọn Header Modal

- `scripts/webapp/static/{manifest.webmanifest,sw.js,pwa/*.png}` + route `/manifest.webmanifest`, `/sw.js` trong `scripts/webapp/app.py`.
- `scripts/webapp/static/index.html`: meta PWA + CSS scoped `@media (display-mode: standalone) and (max-width: 767px)` / `html.pwa-standalone`, `#pwa-bottom-nav` 5 nút (`min-height: 48px`) đồng bộ `switchTab()`; di dời `#btn-viral-60s-preset` vào `#longform-config-box` và tắt tự bật zoom.
- Cập nhật `DESIGN.md` và thêm `test_pwa_manifest_sw_and_clean_modal_header` trong `scripts/test_pipeline_smoke.py`.

---

## Dò Khe Trống AE + Tóm Tắt Mở Đầu + Nhịp Cắt Nhanh (`cue_version: 77`)

- `scripts/longform_vlog.py`: thêm helper `_find_free_ae_slot()` và áp dụng cho `VlogAeFlashCompare` (`48%–80%`), `VlogAeStatCounter` (`16%–48%` & `52%–86%`), `VlogAeCinematicLowerThird` (`24%–82%`); log `[AE Motion v77]`.
- `scripts/webapp/app.py`: tăng `cue_version: 76 → 77`.
- `projects/2026_yep_opswat/04_workspace/longform_config.json` *(cục bộ, không commit)*: bật `overview_enabled: true`, `cut_pace: "fast"`, `enable_extra_overlays: true`, `disable_flash_shake: false`.

---

## Vá Sập AE + Tăng Tốc Giọng + Phủ Thoại 78–88% + Phụ Đề Anh 1:1 + 10 AE (`cue_version: 76`)

- **Chẩn đoán bản `VLOG_94s_9x16_4K_comedy_1798423689` (`v75`):**
  - `[AE Motion v75 WARN] name 'datetime' is not defined` ở slot `film_freeze` làm sập nguyên khối `3e-AE` → mất toàn bộ `film_freeze`, `split_cutout`, `spotlights`, `face_callouts`, `lower_thirds`, `kinetic_quotes`; `photo_cards` cũng đè lên `00:45` `mag_cover`.
  - `_vlog_edge_rate()` bỏ qua tốc độ dương (`+12%`) và ép cứng `"-5%"` khiến giọng đọc chậm rề.
  - `flexible_budget()` chia `seconds / 4.5` nên kịch bản `90s` chỉ có `243` từ (`7` lượt/chương) → `Lời AI 50.2%`.
  - `_fit_english_caption_beats()` để `page_limit = 68/66` khiến cả câu tiếng Anh dài lặp lại dưới từng cụm 3–4 từ tiếng Việt.
- **Đã sửa:**
  - `scripts/narration_coverage.py`: `target_turns = max(1, round(seconds / (2.4 if tight else 4.5)))`.
  - `scripts/longform_vlog.py`: `eff_budget_wps = 5.35` cho `tight`/`nonstop`/`turbo`, prompt `10–13` lượt Setup → Khịa → Lật kèo + callback; `_vlog_edge_rate(fast_mode=True)` kẹp `+14%..+24%`; `_fit_english_caption_beats` chia theo tỉ lệ từ từng cụm tiếng Việt (`page_limit=34/30`); dùng `time.strftime("%b %Y")`; cô lập `try/except` 6 cụm AE; né `_ae_blocked` cho `photo_cards`; tích hợp `VlogAeFlashCompare` + `VlogAeStatCounter`; log `[AE Motion v76]`.
  - `remotion_studio/src/templates/vlog/{types.ts,VlogAeFlashCompare.tsx,VlogAeStatCounter.tsx}` + `Root.tsx`.
  - `scripts/webapp/app.py`: tăng `cue_version: 75 → 76`.

---

## Sửa Cắt Mất Mặt Portrait-in-16:9 + 2 AE Mới + Phủ Thoại 90s (`cue_version: 75`)

- **Chẩn đoán bản `VLOG_94s_16x9_4K_comedy_1798418537` (`v74`):**
  - `00:17` (`SPLIT CUT` `"NHÌN GÓC SOFA KÌA"`), `00:45`/`00:54` (`mag_cover`), `01:14` (`popout`): khung dọc `9:16` đặt vào canvas `16:9` với `objectFit: 'cover'` làm zoom `2.67×` cắt mất đầu/thân nhân vật. Trong khi `00:26` (`16:9` vào `16:9`) sắc nét.
  - `Lời AI 57.3%`: `longform_chapters.json` chỉ có `284` từ (`Ch1: 100w`, `Ch2: 89w`, `Ch3: 95w`), hở 10s im lặng ở `00:34–00:44`.
- **Đã sửa:**
  - `scripts/ae_motion_fx.py`: chặn `face_cy > 80.0` / `< 8.0`, chặn alpha span `< 0.24`, trả thêm `face_cx`, `face_cy`.
  - `remotion_studio/src/templates/vlog/{types.ts,VlogSubjectPopout.tsx,VlogAeSplitCutout.tsx,VlogAeMagazineCover.tsx}`: thêm `sourceAspect`, giữ `bgImgStyle` `cover` mờ nền, dùng `fgImgStyle` `contain` (`center bottom`) khi `orientationMismatch`.
  - `remotion_studio/src/templates/vlog/{VlogAeFilmFreeze.tsx,VlogAeCinematicLowerThird.tsx}` (+ `Root.tsx`): 2 hiệu ứng AE mới (viền phim 35mm + thẻ Lower-Third trong suốt).
  - `scripts/longform_vlog.py`: xoay vòng `("popout", "mag_cover", "film_freeze", "split_cutout", "popout")`, render 1–2 `VlogAeCinematicLowerThird`, truyền `sourceAspect`, tăng `ui_v` vô hiệu cache cũ (`popout: 8`, `mag_cover: 2`, `split_cutout: 4`), thêm quy tắc phủ thoại `>= 85% target_words` cho `total_dur >= 70s`, log `[AE Motion v75]`.
  - `scripts/webapp/app.py`: tăng `cue_version: 74 → 75`.

---

## 1p30s AE Scaling + Tiêu Đề Không Recap + Giọng Nữ (`cue_version: 74`)

- `scripts/longform_vlog.py`: tự chọn `kinetic_slam` (`2.4s`) khi `not _has_ov_hook` trên `pov_comedy`/`vlog_genz`/`couple_debate`; rút khóa nhân vật mở màn xuống `min(1.2, intro_end)`; nâng `_cutout_cap = 5`, `_req_popouts = 7` khi `total_dur >= 75.0` (~10 khoảnh khắc AE trải đều `1p30s`).
- `projects/2026_yep_opswat/04_workspace/longform_config.json` *(cục bộ, không commit)*: cập nhật đúng 3 trường theo yêu cầu (`voice_preset: "edge_hoaimy_koc"`, `target_duration_sec: 90.0`, `overview_enabled: False`).
- Tăng `cue_version: 73 → 74`.

---

## 4× Cutout Chính Diện + 3D Magazine Cover + Anti-Empty Spotlight (`cue_version: 73`)

- **Chẩn đoán bản `VLOG_59s_9x16_4K_comedy_1798393755` (`v72`):**
  - Đã xuất đủ **7 khoảnh khắc AE** (`popouts=1 split_cutouts=1 spotlights=2 face_callouts=2 kinetic_quotes=1`), đỉnh nhất là cảnh nữ đầm đen `00:42` (`FRAME FREEZE`).
  - Còn 3 lỗi nhỏ: `00:22` (`SplitCutout`) cắt trúng lưng áo sọc người đi ngang; `00:28` (`Spotlight`) khóa nhầm cây đèn livestream trống; `00:32` TTS đọc đánh vần `"OPSWAT"`.
- **Đã sửa:**
  - `remotion_studio/src/templates/vlog/VlogAeMagazineCover.tsx` (+ `Root.tsx`, `types.ts`) & tăng độ bật `VlogSubjectPopout.tsx` (`1.18x`, `bgBright: 0.48`).
  - `scripts/ae_motion_fx.py`: quét 3 mốc/clip (`0.25/0.50/0.75`), khóa `cov <= 0.62`, `face_alpha >= 165`, `min_gap_sec = 7.0`; bám mặt YuNet siết `score_thresh=0.72`, `ratio >= 0.0045`, hiện diện `>= 55%` số khung.
  - `scripts/longform_vlog.py`: xoay vòng 4 cutout chính diện (`popout`, `mag_cover`, `split_cutout`, `mag_cover`, `max_popouts=6`), đếm `mag_covers_rendered`, log `[AE Motion v73]`; map `\bOPSWAT\b → Óp-goát` trong `_apply_phonetic_overrides()`. Tăng `cue_version: 72 → 73`.

---

## YuNet ONNX Aesthetic AE Engine + 7–8 Khoảnh Khắc AE (`cue_version: 72`)

- **Chẩn đoán bản `VLOG_59s_16x9_4K_comedy_1798388947`:**
  - Haar Cascade cũ mù `13/17` cảnh (bỏ sót toàn bộ cảnh nữ làm tóc `IMG_0148.MOV`, đầm đỏ, bàn tiệc) nên AE toàn bắt cảnh nam ngồi sofa `IMG_0146.MOV` / `IMG_0153.MOV`.
  - YuNet ONNX có sẵn trong repo bắt `15/17` cảnh `conf 0.88–0.93` (cả nữ đầm đỏ `20261218_173857170.MP4`, `sat=0.60, ratio=0.0250` và nữ đầm đen `IMG_0860.MOV`, `ratio=0.0586`).
- **Nâng cấp đã triển khai:**
  - `scripts/ae_motion_fx.py`: dùng singleton `cv2.FaceDetectorYN` (`face_detection_yunet_2023mar.onnx`, fallback Haar) cho cả chọn cảnh lẫn `track_face_callout_keyframes()`; thêm `_measure_vibrancy()` (`sat * 140.0 + brightness bonus`), loại khung xa (`< 0.0040`), `min_gap_sec = 10.0`, trả kèm `source_clip`.
  - `scripts/longform_vlog.py`: chuyển AE Motion Suite (`3e-AE`) chạy **trước** `photo_cards` (`3e`), mở rộng `max_popouts=5` (3 cutout luân phiên không lặp clip), tối đa **2× `VlogAeSpotlight`** + **2× `face_callout`** ưu tiên clip chưa dùng cutout (`buffer 0.3s`), **1× `VlogAeKineticQuote`**, log `[AE Motion v72]`.
  - `scripts/style_dna.py`: thêm *đã ghê → feels so good*, *là thiệt → is for real*, *buồn thiệt → truly miss them* (`en_subs_cache_v5.json`). Tăng `cue_version: 71 → 72`.

---

## AE Motion Suite (5 Hiệu Ứng) + Câu Chuyện Có Chiều Sâu (`cue_version: 71`)

- **5 Hiệu ứng After Effects thay phiên không lặp trong `render_vlog_remotion_overlays` (`3f`):**
  1. `VlogSubjectPopout` (`ui_v: 5`): Magazine Depth Pop-Out (cắt nền cận đẹp nhất + chữ khổng lồ sau người).
  2. `VlogAeSplitCutout` (`ui_v: 1`): Comic Split-Panel Cutout (chia đôi chéo Spider-Verse, halftone dots, ruy-băng chữ + viền chromatic).
  3. `VlogAeSpotlight` (`ui_v: 1`): Face-Tracked Spotlight Scanner (làm dịu xung quanh, vòng khóa HUD xoay bám mặt + thẻ chấm điểm).
  4. `VlogStickerOverlay` `variant="face_callout"` (`ui_v: 20`): Bong bóng nội tâm bám mặt trên clip *khác* (không bị Pop-Out chiếm chỗ).
  5. `VlogAeKineticQuote` (`ui_v: 1`): Kinetic Typography Quote Slam cho câu nói ý nghĩa/chốt hạ ở `68%–94%` clip (gạch chân bút highlight, an toàn nửa trên).
- **Nội dung & Kỹ thuật:**
  - `scripts/ae_motion_fx.py`: `_pick_headline_for_time()` lấy cụm 2–4 từ riêng từ `caption_sentences`, khử trùng qua `used_headlines`.
  - `scripts/longform_vlog.py`: thêm *CƯỜI 75% – THẤM 20% – CHỐT DUYÊN 5%* & mục tiêu `78%–88%` thoại; không chặn nhân vật nói lúc `00:00` khi có `overview_window` và chỉ chặn `outro` khi `not _skip_generic_outro`; log `[AE Motion v71]` đầy đủ 5 bộ đếm.
  - `scripts/style_dna.py`: bổ sung `sập kèo`, `lật kèo`, `tự vả`, `cứng đơ` (`en_subs_cache_v4.json`). Tăng `cue_version: 70 → 71`.

---

## Nhân Vật Hiện Trọn Lượt Nói + Guaranteed Close-Up AE Pop-Outs (`cue_version: 70`)

- **Chẩn đoán bản `VLOG_59s_16x9_4K_comedy_1798382524`:**
  - Zero-zoom thật (`enable_motion_zoom = False`), rút gọn `Bé Khánh` (hết vỡ khung), bong bóng bám mặt `"CĂNG RỒI!"` (`00:31–00:33`) sắc nét, không còn màn đen Outro cuối clip, không còn đè 2 huy hiệu.
  - Tuy nhiên, `_speaker_turn_sticker_windows()` vẫn bỏ lượt nói mở đầu (`low = main_window[0]`) và cắt cụt huy hiệu ở `2.85s`; đồng thời `popouts` bị tụt về `0` do 1 khung cận đẹp nhất bị `photo_cards` chiếm chỗ sau khi chấm điểm.
  - Một số câu fallback GTX dịch sát nghĩa (*"tới công chuyện"* → *"comes to work"*, *"kẹp mái"* → *"bangle"*, *"dậm kỹ"* → *"click carefully"*).
- **Đã sửa:**
  - `scripts/longform_vlog.py`: refactor `_speaker_turn_sticker_windows()` + `_subtract_intervals()` (giữ lượt `00:00`, gộp cùng người `gap <= 1.25s`, hiện hết lượt nói, chỉ khoét khoảng đè `pops`/`blocked`/thẻ chương cùng bên); truyền `blocked_windows=_ae_blocked` cho `extract_subject_popout_assets()`, tăng `VlogSubjectPopout` `ui_v: 4`, log `[AE Motion v70]`.
  - `scripts/ae_motion_fx.py`: nhận `blocked_windows`, lọc trước khi lấy mẫu `18` khung (`12%–88%`), ngưỡng `0.0045` kèm fallback `n_faces >= 1`.
  - `scripts/style_dna.py`: thêm `_SLANG_PRE_GTX_REPLACEMENTS` + `_apply_slang_pre_gtx()` và bump `en_subs_cache_v3.json`. Tăng `cue_version: 69 → 70`.

---

## Close-Up AE Pop-Out + Rút Gọn Tên `(...)` + Zero-Zoom Thật (`cue_version: 69`)

- **Chẩn đoán bản `VLOG_59s_16x9_4K_comedy_1798379831`:**
  - `VlogSubjectPopout` (`00:18`) và `face_callout` (`00:31`) đã chạy thật (`popouts=1 face_callouts=1`), nhưng popout `00:18` chọn phải khung phòng xa có 1 người ngồi nhỏ ở xa nên nhìn không "đã" như cảnh cận.
  - `Bé Khánh (em trai hàng xóm)` bị cắt dở `Bé Khánh (em t` làm vỡ badge.
  - `00:39` bị đè 2 huy hiệu `Như 3H` sát nhau.
  - `punch_zoom_wins` vẫn kích hoạt qua `punch_zoom_on_sfx` ngay cả khi người dùng tắt `enable_motion_zoom`.
- **Đã sửa:**
  - `scripts/ae_motion_fx.py`: `_measure_face_prominence()` ưu tiên khung cận/trung có `face_ratio >= 0.010` (`face_ratio * 2200.0 + n_faces * 25.0`), `max_popouts=4` (lấy tối đa 2 popout sau khi tránh `photo_cards`).
  - `scripts/longform_vlog.py`: thêm `_display_speaker_name()` (chỉ dùng khi hiển thị video ở `VlogSpeakerBadge`, `vs_scoreboard`, `creditLine`, `chat_duo`, giữ nguyên `(...)` cho AI prompt); siết khoảng cách `pop_start - 0.50 .. end + 0.25`; tắt luôn `punch_zoom_wins` khi `enable_motion_zoom = False`.
  - `remotion_studio/src/templates/vlog/VlogStickerOverlay.tsx`: tăng cỡ chữ & padding `face_callout` (`23/22px`).
  - `scripts/webapp/static/index.html`: thêm ghi chú `#speaker-paren-hint` trong `#wrap-speaker-personas`. Tăng `cue_version: 68 → 69`.

---

## AE Real Activation + Nhân Vật Không Khung Lớn + Chống Zoom Mất Hình (`cue_version: 68`)

- **Chẩn đoán bản `VLOG_59s_16x9_4K_comedy_1798376225`:**
  - `plan.json` dùng khóa `segments` (22 cảnh) và `target_duration_sec`, không phải `clips`/`total_duration` → `v67` trả về `0` cảnh Freeze-Frame Pop-Out và `0` bong bóng bám mặt.
  - `enable_motion_zoom = True` cộng chồng Ken Burns + punch-zoom `1.22x` gây cắt mất hình/mặt.
  - `avatar_dock` nhốt nhân vật trong vòng tròn `88px` quá bó cục; `speaker_pop_moments` chỉ xuất hiện 2 lần và nhỏ (`0.22`).
  - `VlogOutro` màn đen 5s đè cuối clip vì điều kiện ẩn cũ đòi `enable_extra_overlays = False`.
- **Đã sửa:**
  - `scripts/ae_motion_fx.py` & `scripts/longform_vlog.py`: đọc `segments or clips`, `target_duration_sec`, ưu tiên `3f` tránh `photo_cards` qua `_photo_card_windows`, log `[AE Motion v68] popouts=... face_callouts=...`, `min_gap_sec = 14.0`, `18%–86%`.
  - `remotion_studio/src/templates/vlog/VlogSpeakerBadge.tsx` (`ui_v: 12`): bỏ khung tròn `avatar_dock`, tăng cutout tự do viền die-cut trắng (`voice_island: 230/185px`, `avatar_dock: 210/172px`, `speaker_pop_moments: 0.31/0.29`), `auto_mix` mặc định chọn `voice_island` + Edge Peek (`limit = max(5, min(9, ceil(span/10)))`, cách nhau `>= 7.5s`).
  - `scripts/longform_vlog.py`: tắt Ken Burns trên `pov_comedy`/`vlog_genz`/`couple_debate`, giảm punch-zoom còn `1.10x` (`0.32s`), ẩn `VlogOutro` màn đen khi không có ảnh kết.
  - `scripts/style_dna.py`: bump `en_subs_cache_v2.json`. Tăng `cue_version: 67 → 68`.

---

## After-Effects Motion Engine (`cue_version: 67`)

- **Tách chủ thể Freeze-Frame & Bám mặt local (`scripts/ae_motion_fx.py`):**
  - `extract_subject_popout_assets()`: chọn tối đa 2 khung đẹp nhất (`25%–85%`, ưu tiên có mặt người, cách nhau `>= 16s`), tách nền local bằng `sticker_background.cutout(..., mode="ai")` (kiểm định alpha coverage `6%–78%`, fail-soft).
  - `track_face_callout_keyframes()`: bám mặt Haar cascade (OpenCV `5.1.0`), làm mượt EMA và kẹp biên an toàn `[14..86]`, `[14..78]`.
- **Remotion AE Components (`remotion_studio/src/`):**
  - `VlogSubjectPopout.tsx`: nền đông cứng mờ dần → typography khổng lồ lao ra **sau** chủ thể → cutout nhân vật viền die-cut trắng bật lên `1.15x` + flash shutter + tem góc `FRAME FREEZE`.
  - `VlogStickerOverlay.tsx` (`ui_v: 17`): thêm `variant: "face_callout"` bám theo `trackPoints` kèm đường cong mũi tên + vòng khóa tâm điểm + bong bóng nội tâm.
- **Độ mượt âm thanh, Hook & Bản địa hóa (`scripts/longform_vlog.py`, `scripts/style_dna.py`, `scripts/webapp/app.py`):**
  - `_apply_emotion_prosody_pcm()`: FFmpeg `asetrate+aresample+atempo` (`excited/surprised: 1.032`, `amused: 1.018`, `sigh/deadpan: 0.972`) sau chuẩn hóa tempo.
  - Mở khóa đủ 28 SFX trong `_allowed_explicit_sfx`, siết `_sfx_min_gap = 1.2s` cho clip hài `<= 68s` và kẹp `gain <= 0.28` cho `ui_fx` để qua cổng `_filter_longform_sfx`.
  - Hook 3s `trailer_montage` nâng lên **5 cắt nhanh** (`<= 3.2s`) và ưu tiên khuôn mặt trên toàn bộ các cắt mở màn cho `pov_comedy`/`vlog_genz`/`couple_debate`.
  - Nhận diện **4 màu nhân vật riêng biệt** `(color_a, color_b, #34D399, #FB7185)` trong `VlogSpeakerBadge`.
  - Từ điển slang TikTok Việt (*hết cứu, tới công chuyện, keo lỳ, báo thủ, đỉnh nóc kịch trần, gánh còng lưng, bốc phốt, xả vai...*) trong `translate_srt_lines_to_english()`.
  - Tăng `cue_version: 66 → 67`.

---

## Bùng Nổ Hook 60s + Studio Voice Polish + Mở Khóa 1.000+ Sticker & Ảnh (`cue_version: 66`)

- **Chẩn đoán nguyên nhân gốc từ `VLOG_81s_16x9_4K_comedy_1798367697` (`2026_yep_opswat`):**
  - Dù kho có **502 `animated_stickers` + 500 `lottie_stickers` + 12 `stickers` + 12 `photo_cards` + 28 `SFX`**, video ra **`Sticker 0`** do `longform_config.json` của project đang lưu `sticker_density: "off"`, `sticker_reactions: "off"`, `raw_speech_pops: "off"`, `enable_motion_zoom: false` và `render_spec.json` tắt `enable_extra_overlays: false`, `disable_photo_cards: true`.
  - Mục tiêu `78s` (thực tế `80.7s`) làm lời AI chỉ phủ `54.3%` (tham khảo `78–92%`).
- **Nâng cấp đã triển khai:**
  - `STUDIO_VOICE_MASTER_AF` (`scripts/longform_vlog.py`): thêm EQ ấm ngực (`220Hz +1.8dB`), rõ chữ (`3.1kHz +1.4dB`), de-esser giảm chói gắt (`6.8kHz -2.4dB`), `acompressor` + `loudnorm -14 LUFS` + `alimiter 0.86`.
  - `build_viral_60s_hook_overrides()` + mở khóa `VlogStakesTracker`/`social_toast` khi `sticker_density == "meme"` & `enable_extra_overlays == True` ngay trên clip `<= 68s`.
  - Nút 1 chạm **`🔥 Bùng Nổ 60s Hook`** (`applyViral60sHookPreset()`) trên header `#auto-pipeline-modal` (`scripts/webapp/static/index.html`) + tăng `cue_version: 65 → 66` và log gợi ý khi `actual < low` (`scripts/webapp/app.py`).

---

## Bứt Phá Hài Toàn Diện (`cue_version: 65`)

- **Diệt lỗi kỹ thuật từ audit `VLOG_81s_9x16_4K_comedy_1798363640_480p.mp4`:**
  - **`VlogSpeakerBadge.tsx` (`ui_v: 11`):** bỏ `enterP`/`exitP`/`slideX` khỏi `voice_island` và `avatar_dock` → giữ `opacity: 1` + chuyển động tuần hoàn mượt tuyệt đối khi lặp `loop_windows`.
  - **`auto_mix` Hybrid (`scripts/longform_vlog.py`):** chọn ngẫu nhiên 1 kiểu nền (`voice_island`/`avatar_dock`) **kèm bật `speaker_pop_moments` (Edge Peek)** ở các câu chốt đắt nhất.
  - **Chống mất lời Hook `00:00`:** kẹp `overview_hook` `<= 12` từ ở prompt & `_punch_up_comedy_script()`; tự kéo `atempo` (tối đa `1.35x`) khi `ov_pcm` dài hơn `ov_win - 0.20s`.
- **Nâng cấp tạo tiếng cười thật:**
  - **SFX hài nổi bật:** `pov_comedy` `max_gain: 0.29 → 0.42`, `vlog_genz` & `couple_debate` `→ 0.36`.
  - **Comedic Snap-Zoom `1.22x` (`16:9` & `9:16`):** phóng nhanh `0.45s` vào punchline trên cả nhánh `layout_mode in ("auto", "fit")` lẫn `crop`.
  - **Deadpan Contrast (`4.75 wps`)** cho nhân vật có tính cách *"mặt lạnh / deadpan / điềm tĩnh"* tương phản với nhân vật cà khịa nhanh (`5.5–5.85 wps`); thêm quy tắc **Running Gag & Mồi tiếng cười thật**. Tăng `cue_version: 64 → 65`.

---

## Đại Tu Speaker Badge + 4 SFX Hài Viral + Few-Shot Comedy (`cue_version: 64`)

- **Remotion `VlogSpeakerBadge.tsx` (`ui_v: 10`) & `types.ts`:**
  - Gỡ huy hiệu chấm `!` / `✦` nổi trên góc ảnh nhân vật custom; làm mảnh viền `voice_island` (`1.5px`, kính mờ `blur(12px)`); thu gọn `speaker_pop_moments` (`0.22/0.21`, đặt theo `bottom: 18%/26%` bỏ nét vẽ tia tay thô); thêm mới **`avatar_dock`** (avatar tròn kính mờ + viền sáng + 3 thanh sóng âm gọn).
- **Random 1 kiểu đồng nhất mặc định (`scripts/longform_vlog.py`, `scripts/webapp/app.py`, `scripts/webapp/static/index.html`):**
  - `auto_mix` chọn cố định **1 kiểu đẹp nhất/video** từ `("voice_island", "speaker_pop_moments", "avatar_dock")` bằng hash `video_title + channel_name`; map tương thích ngược `discord_ring → avatar_dock`, `cutout_pop_card → speaker_pop_moments`.
  - Đổi mặc định `OneClickPipelineReq.speaker_badge_style = "auto_mix"` và tinh gọn `<select id="auto-speaker-badge-style">` trên UI.
- **4 SFX Hài Viral Mới (`scripts/generate_audio_assets.py`, `scripts/longform_vlog.py`):**
  - Tạo `sfx_sad_trombone.wav`, `sfx_rimshot.wav`, `sfx_bruh_drop.wav`, `sfx_gasp_pop.wav`, gắn đủ vào `VIBE_SFX_PROFILES` (`pov_comedy`, `vlog_genz`, `creative_internet`, `couple_debate`) và `_punch_up_comedy_script()`; mở `_max_sfx_drops = 4`, `_min_drop_gap = 9.5` cho `pov_comedy`/`couple_debate`.
- **Few-Shot Hyperbolic Comedy (`scripts/longform_vlog.py`):**
  - Cấm thêm các câu đệm hiền (*"tiện quá tiện"*, *"cười muốn xỉu"*, *"mệt rã"*, *"chạy trời không khỏi"*, *"sang như tổng tài"*, *"mặt bất ổn"*, *"năm sau lại bày đặt"*, *"mệt mà vui"*) và thêm 3 cặp ví dụ Few-Shot trước/sau (phóng đại phi lý, tự vả + nội tâm, chốt khô callback). Tăng `cue_version: 63 → 64`.

---

## Audit Video Thực Tế: Face-First Hook + Clean VieNeu + True Zero-Overlay (`cue_version: 63`)

- **5 lỗi thực tế bắt được khi xem `VLOG_81s_9x16_4K_comedy_1798352101_480p.mp4`:**
  1. `00:00` mở bằng hộp xốp xương gà → thêm `_score_frame_has_face()` (OpenCV Haar cascade, fail-soft `0.0`, `+35.0` cho `is_climax_pick`).
  2. Tiếng *"hự / ừm / hầy"* mỗi 4–5s → strip `[hắng giọng]` và bỏ tự chèn `[cười]`/`[thở dài]` mỗi 3 câu trước VieNeu; bỏ hướng dẫn chèn tag ngoặc vuông khỏi prompt Punch-Up (vẫn giữ `emotion`).
  3. Lệch hình 2–3s (`sáng ra phố` / `chén nước chấm`) → `_punch_up_comedy_script()` khóa `offset_ratio = orig_fid_offsets[fid]` khi `frame_id` khớp; bổ sung **Contrast Humor / In-Media-Res / Rule-of-Three**.
  4. `8` thẻ `photo_cards` vẫn tự hiện → thêm `disable_photo_cards: bool = False` trong `app.py` (không đụng `longform_config.json` gốc).
  5. `VlogOutro` 5s đè tiếng cười thật lúc `01:15` → tự bỏ qua `VlogOutro` trên `pov_comedy`/`vlog_genz`/`couple_debate` khi không có `_ending_photo_rel` và `enable_extra_overlays=False`. Tăng `cue_version: 62 → 63`.

---

## Văn Nói Sài Gòn + Giữ Trọn Emotion/Vocal Tags (`cue_version: 62`)

- **Sửa mất biểu cảm trong `_punch_up_comedy_script()` (`scripts/longform_vlog.py`):**
  - Truyền `emotion` vào `draft_payload`, validate & giữ lại `emotion` hợp lệ (`amused` mặc định) trên từng câu sau Punch-Up để VieNeu không đọc đều đều.
  - Ép **Văn Nói Sài Gòn đời thật** (cấm văn viết caption Facebook), khuyến khích `[cười]` / `[thở dài]` / `[hắng giọng]` tự nhiên ở 2–3 chỗ đắt mỗi chương, gom cụm **tung – hứng – chốt khô** (`6–8` lượt/chương, `7–14` từ) thay vì cắt vụn 31 câu ping-pong.
- **Tempo câu đáp ngắn (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - `_normalize_sentence_tempo_pcm()`: hạ `if words < 5` → `if words < 3` để câu phản xạ 3–4 từ không bị đọc rề rà. Tăng `cue_version: 61 → 62`.

---

## Phòng Biên Kịch Hài Viral + Pure-Camera Punch-Zoom (`cue_version: 61`)

- **Gỡ khung `"ranking"` máy móc & thêm `_punch_up_comedy_script()` (`scripts/longform_vlog.py`):**
  - `VIBE_HOOK_POOL["pov_comedy"]`: `("cold_banter", "flash_forward", "countdown")` (gỡ `"ranking"`).
  - Pass text-only sau Bước 2 viết lại câu nhạt/công sở thành đối đáp bắn tỉa `6–13` từ theo 4 cơ chế hài TikTok Việt (lồng nội tâm, tương phản 2 mặt, tự vả, chốt khô deadpan `4–8` từ); bắt buộc gọi `C/D` vào tung hứng nếu có khách mời; validate chặt speaker/banned words/`frame_id` và fail-soft khi JSON lỗi.
- **Nhịp hài thuần Camera & Audio (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - Mở `punch_zoom_wins` khi `enable_motion_zoom or bool(vp_prof.get("punch_zoom_on_sfx"))` để `pov_comedy` vẫn có cú giật zoom punchline sắc nét mà không cần overlay hay color filter.
  - `pov_comedy` / `couple_debate` cho phép tối đa `3` BGM micro-drops (`0.75s`, cách nhau `>= 11s`, bổ sung `boing`). Tăng `cue_version: 60 → 61`.

---

## Tăng Tốc Giọng + Đủ Ngữ Cảnh & Điểm Nhấn (`cue_version: 60`)

- **Tốc độ đọc giòn & dứt khoát hơn (`scripts/longform_vlog.py`):**
  - `build_longform_voice_and_srt()` nâng ngưỡng `min_wps/max_wps/target_wps`: `fast (5.45–6.40 / 5.85 wps, max_factor=1.34)`, `strong (5.15–6.10 / 5.50 wps)`, `soft (3.95–4.85 / 4.40 wps)`, `_fast_vibe/_energetic_voice_vibe (5.10–6.05 / 5.45 wps)`, mặc định trầm (`4.60 wps`).
- **3 chương cân đối & Đủ ngữ cảnh (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - `build_longform_timeline_plan()`: đổi ngưỡng `if actual_total <= 75.0:` → `if actual_total <= 68.0:` để video `72–105s` (điển hình bản `78s`) tự chia **3 chương** thay vì nhồi 2 chương.
  - `generate_longform_chapter_script()`: bổ sung quy tắc `ĐỦ NGỮ CẢNH & ĐIỂM NHẤN (CONTEXT-FIRST STORYTELLING)` cấm dồn quá 45% số câu vào chặng chuẩn bị đầu, bảo đảm đủ câu cho mọi mốc cao trào trong Brief, và kẹp câu kết cuối cùng `8–12` từ để không bị rơi `timing_conflict`. Tăng `cue_version: 59 → 60`.

---

## Chế Độ Cô Đọng 60s · Gu Khó Tính Anti-Cringe (`cue_version: 59`)

- **Anti-Cringe & Human Storytelling (`scripts/longform_vlog.py`):**
  - Tinh chỉnh `3-ACT VIRAL RETENTION ARCHITECTURE`: giữ `0–3.5s Hook` tương phản sắc, chuyển ý tự nhiên gọi đích danh chi tiết sắp tới, và `Callback Payoff 8 giây cuối` trả về tiếng cười/ấm áp thật (**bỏ ép câu hỏi chia phe / mời comment**).
  - Thêm khối `CHUẨN KHÁN GIẢ KHÓ TÍNH (DUYÊN, ĐỜI THƯỜNG, KHÔNG GỒNG — ANTI-CRINGE)` cấm tả lại đồ vật hiển nhiên trong hình & văn mẫu AI (`chấm X điểm`, `phe phản biện`, `bằng chứng sống`, `chốt lại nha`, `còn bạn chọn phe nào?`...); tự thêm `CHẾ ĐỘ CÔ ĐỌNG 1 PHÚT (<= 68s)` khi `total_dur <= 68.0`; nâng `vibe_writing_dna["pov_comedy"]` theo chất deadpan bạn thân trêu nhau.
- **Lọc cảnh & Restraint thị giác cho `<= 68s` (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - `build_longform_timeline_plan()`: siết `tolerance = max(5.0, requested_total / 12.0)` và thêm `_vis_q` (từ `visual_score` / `energy_score` / `sharpness + brightness`) để bỏ cảnh B-roll tĩnh/mờ/tối trước cảnh đẹp khi cô đọng `<= 68s`.
  - Thêm `_select_condensed_photo_cards()` chia đều tối đa **4 ảnh** trên video `<= 68s` (dùng đồng nhất cho cả `_pc_enabled_pre` lẫn `_enabled_photos` để chống đè chữ); hạ trần `_dir_stk_cap <= 10`, `_dir_pop_cap <= 4`, `_special_fx_cap <= 4`. Tăng `cue_version: 58 → 59`.

---

## Đạo Diễn Giọng Đọc 4 Mức & AI-Directed Opening (`cue_version: 58`)

- **Mở khóa câu mở đầu sáng tạo (`scripts/longform_vlog.py`):**
  - Thêm khối `AI-DIRECTED OPENING` (4 hướng vào bài Chương 1 do AI tự chọn theo cảnh đầu & vibe).
  - Chuyển `opening_catchphrase` từ ép cứng nguyên văn sang chất giọng gợi ý ở vibe đời thường/hài (AI tự biến tấu hoặc bỏ qua nếu vào thẳng đối đáp hút hơn) và cho phép **bỏ qua hoàn toàn** ở vibe trầm/trinh thám/phim (`cinematic_deep`, `detective_mystery`, `movie_recap`, `docu_natgeo`, `retro_nostalgia`).
- **4-Tier Voice Director & Tight Banter Pacing (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - Parser chấp nhận `delivery` 4 mức: `fast / soft / strong / normal`; hỗ trợ `delivery == "fast"` xuyên suốt VieNeu (`vn_temp +0.03`), F5-TTS (`f5_speed * 1.07`), và Edge-TTS (`rate_delta +6`, `speed_delta +0.07`).
  - Tự nâng câu phản xạ ngắn / `comeback` / `punchline` ở 9 vibe sôi nổi (`_energetic_voice_vibe`) lên `fast`; chuẩn hóa tốc độ theo từng `delivery` (`fast: 5.65 wps`, `strong/energetic: 5.20 wps`, `soft: 4.20 wps`, `calm: 4.45 wps`) và siết `pause_sec <= 0.12s` cho `fast`. Tăng `cue_version: 57 → 58`.

---

## Nâng Cấp Hook Thực Chiến (`cue_version: 57`)

- **Visual Hook-First & Escalating Pacing (`scripts/longform_vlog.py`):**
  - `trailer_montage` Shot #1 (khi không có `is_golden_hook`) chọn cảnh đỉnh cao từ nửa sau `50%–92%` timeline (ưu tiên điểm hình + thoại/tiếng cười thật, chống trùng clip ở các shot tiếp theo).
  - Các vibe sôi nổi (`couple_debate`, `pov_comedy`, `detective_mystery`, `movie_recap`, `vlog_genz`) khi có `>= 12` cảnh tự tăng nhịp cắt `~14%` ở đoạn cao trào (`58%` đến trước 2 cảnh kết, giữ sàn `>= 1.25s`, không đụng `must_keep_golden`).
- **Kịch bản 3 hồi Pattern Interrupt → Micro-Cliffhanger → Callback (`scripts/longform_vlog.py`):**
  - Nâng cấp trực tiếp trong `generate_longform_chapter_script()` (`0` lượt AI phụ): cấm chào hỏi ở 0–3.5s, cấm câu chuyển ý sáo rỗng, bắt buộc gọi đích danh mốc cụ thể chặng sau & callback trả lời câu hỏi đầu clip trong 8s cuối.
- **Audio Cinema Polish (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - Thêm `Hook-to-Chapter1 Transition Dip` (`ov_e - 0.12s → ov_e + 0.22s`) và tối đa **2 micro-drop BGM (`0.85s`)** ngay tại SFX đinh (`>= 14s` cách nhau). Tăng `cue_version: 56 → 57`.

---

## Hoàn Thiện 3 Nâng Cấp Còn Lại: dHash Dedupe + Swipe Triage 1 Tay + Opt-In Overlay

- **Phát hiện trùng góc bằng Perceptual dHash (`scripts/best_photos.py`, `scripts/webapp/app.py`):**
  - Thêm `_compute_dhash_64()`, `_hamming64()`, `dedupe_similar_photos()` (gắn `similar_to` theo thứ tự ưu tiên `favorite → picked → reserve` + `score`, tuyệt đối không xóa ảnh gốc) và `dedupe_album()`.
  - Tự chạy khi `extract_best_photos()` hoàn tất; bổ sung `POST /api/best-photos/dedupe` để quét lại album cũ.
- **Chế độ Duyệt Ảnh Nhanh 1 Tay (`scripts/webapp/static/index.html`):**
  - Thêm `#bp-swipe-modal` (`👆 Duyệt nhanh`) cạnh `#bp-lightbox`: hỗ trợ `pointerdown/move/up` kéo phải `❤️ THÍCH` / trái `✕ ẨN` kèm tem nghiêng trực quan, double-tap/`🔍 Soi` phóng `2.2x` (`transform-origin: 50% 30%`), `-0.25s / +0.25s`, `↩️ Hoàn tác`, và phím tắt PC (`←` / `→` / `↓` / `Space` / `Z` / `Esc`).
  - Thêm nút **`🧹 Quét trùng góc`** trong `#bp-review` và chip lọc **`🧹 Ẩn góc trùng (N)`** trong `#bp-tabs`.
- **Checkbox Opt-In Overlay Nâng Cao (`scripts/webapp/app.py`, `scripts/webapp/static/index.html`):**
  - Thêm `enable_extra_overlays: bool = False` và `enable_channel_hud: bool = False` xuyên suốt `ShortPipelineReq`, `OneClickPipelineReq`, `PIPELINE_DEFAULT_KEYS`, `_req_for_project`, `ov_sig_obj`, bản sao `visual_direction` cho `render_vlog_remotion_overlays`, `audio_cues` cho `render_longform_ffmpeg_vlog`, và 2 checkbox `#chk-enable-extra-overlays`, `#chk-enable-channel-hud` trong `#auto-pipeline-modal`.
- **Kiểm thử:** `py_compile` = **0**, `node --check` = **OK**, `unittest` (`5` bộ test) = **150/150 OK (`12.29s`)**. Playwright (`1280×800`, `390×844`, `320×568`): **`0` lỗi console**, `sw=390` / `sw=320` không tràn ngang, chip ẩn trùng & swipe modal & 2 checkbox mặc định `false` hoạt động chính xác.

---

## Kiểm Toán 9 Vibe YEP + Gỡ Overlay Tự Thêm + Chống Lặp Tiêu Đề (`cue_version: 56`)

- **Tắt mặc định overlay tự thêm & tôn trọng cấu hình (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - `VlogStakesTracker` và `social_toast` chỉ chạy khi `bool(vd.get("enable_extra_overlays"))` (mặc định `False`).
  - `ch_hud` drawtext cố định suốt video chỉ vẽ khi `bool(cues_dict.get("enable_channel_hud"))` (mặc định `False`; `channelBadge` đầu `VlogHookTitle` vẫn giữ đẹp).
  - Thêm tham số `disable_flash_shake: bool = False` vào `render_longform_ffmpeg_vlog()` và truyền từ `app.py`: `disable_vibe_filter=True` chặn `dramatic_bw_wins` + `rgb_glitch_wins`; `disable_flash_shake=True` chặn `flash_impact_wins` + `rgb_glitch_wins`.
- **Chống va chạm `photo_cards` vs `pop_text` (`scripts/longform_vlog.py`):**
  - Pre-compute vị trí `photo_cards` vào `_pc_reserved` trước vòng `director_cues` và gộp vào `_special_blocked`, tái sử dụng `_pc_precomputed_times` khi render `photo_cards` — loại bỏ đè chữ kiểu `TỚI SÁNG?` ở `debate @ 62s`.
- **Sửa lỗi Remotion & Chất lượng hiển thị (`VlogStickerOverlay.tsx`, `VlogHookTitle.tsx`, `longform_vlog.py`):**
  - Bảo vệ `exitStart < exitEnd` cho cả `exit` và `toastExit` trong `VlogStickerOverlay.tsx` (`ui_v: 16`) — diệt crash `[LongForm Remotion WARN] VlogStickerOverlay failed (1)`.
  - Tăng tốc `VlogHookTitle.tsx` (`ui_v: 6`) `typeEnd` về ~`16` frames (`~0.55s`) để không bị cắt dở chữ (`tới b|`, `ở Vinhom|`).
  - Đậm hóa nền phụ đề `cinema_box` (`&H30070B14`, chữ `#FFFFFF`, fade `55ms`) để dễ đọc trên cảnh đêm (`detective @ 1.2s`). Tăng `cue_version: 55 → 56`.
- **Phân hóa tiêu đề 9 vibe (`scripts/style_dna.py`):**
  - Thêm `title_angle` bắt buộc riêng cho cả 9 vibe (`pov_comedy`, `vlog_genz`, `couple_debate`, `couple_podcast`, `detective_mystery`, `movie_recap`, `food_cafe`, `travel_vlog`, `cinematic_deep`) và chèn vào `format_vibe_showrunner_prompt_block()` để chặn lặp mô-típ `"AI CÒN TỈNH?"`.
- **Kiểm thử:** `npx tsc --noEmit` = **0**, `py_compile` = **0**, `unittest` (`test_pipeline_smoke.py` + `test_pipeline_state_recovery.py` + `test_album_reactions.py` + `test_mcp_v2.py` + `test_mcp21.py`) = **149/149 OK (`14.45s`)**.

---

## Tối Ưu Tách Ảnh Đẹp: Gom Đa Clip AI Vision + Mặc Định `0 Usage` + Soft-Floor Reserve

- **Gom Đa Clip AI Vision (`scripts/best_photos.py`, `scripts/webapp/app.py`):**
  - `_select_with_ai()` hỗ trợ `per_clip_target` và `clip_groups` (liệt kê nhóm id từng clip trong 1 prompt) và tự nới giọng chấm cho `0 < min_score < 8.0` (chỉ giữ chế độ khắt khe khi `min_score >= 8.0`).
  - `extract_best_photos()` khi `count_mode != "total" and use_ai and len(videos) > 1`: quét Local từng clip (`pool_size=3..4`, `0` usage), sau đó đóng gói thành các cụm `<= 27` ảnh (~9 clip/lượt gọi AI Vision).
  - `_run_photo_queue()` xử lý theo cụm `chunk_size = 9` khi bật AI Vision (giữ `chunk_size = 1` cho `fast` local) và vẫn nhường tài nguyên giữa mỗi cụm.
- **Không còn về tay trắng (`scripts/best_photos.py`):**
  - Sửa bug ẩn dòng 1631: gỡ ép cứng `min_score = max(7.5, float(min_score or 0))` ở `hero_mode`, tôn trọng đúng lựa chọn `6.5` / `0.0` của người dùng.
  - Thêm **Soft-Floor Reserve** khi `min_score <= 7.0`: clip có ứng viên `local_score >= 0.25` mà chưa vượt ngưỡng vẫn được giữ 1 ảnh nét nhất ở nhóm `reserve` (Dự phòng) thay vì bỏ trắng.
- **Preset mặc định `0 Usage` & Ước tính lượt AI (`scripts/webapp/static/index.html`):**
  - Tab 7 mặc định chọn **`⚡ Nhanh (0 lượt AI · Local)`**, `#bp-speed = "fast"`, `#bp-min-score = "6.5"`, `#bp-use-ai` bỏ tích mặc định.
  - `bpSpeed()` hiển thị trực tiếp số lượt AI dự kiến trong `#bp-hint` theo số clip đang chọn (VD: `51 clip → ~6 lượt AI Vision`, `Album 12 → ~3 lượt`).
- **Kiểm thử:** `py_compile` = **0**, `node --check` = **OK**, `unittest` (`test_pipeline_smoke.py` + `test_pipeline_state_recovery.py` + `test_album_reactions.py` + `test_mcp21.py`) = **136/136 OK (`14.61s`)**. Playwright Tab 7 (`1280×800`, `390×844`, `320×568`): `0` lỗi console.

---

## Live Activity & Hàng Đợi Tách Ảnh Thống Nhất (`PHOTO_QUEUE` + `active_photo_job`)

- **Backend (`scripts/webapp/app.py`):**
  - Định tuyến `POST /api/best-photos/extract` qua `PHOTO_QUEUE` (fallback `_start_album_job` chỉ cho project `"default"`).
  - Tách `_raw_best_photos_job()`, `_photo_queue_job_snapshot()` và `_get_active_photo_job_summary()` không nested-lock; sửa deadlock `PHOTO_QUEUE_LOCK` trong `api_photo_queue_status()`, `_start_album_job()` và `_run_photo_queue()`.
  - `/api/pipeline/status` trả thêm `active_photo_job` (hỗ trợ cả `source="queue"` lẫn `source="direct"` như `curate`/`repair`/`undo`), `media_gate_busy`, và `photo_queue`.
  - `_run_pipeline_worker()` thay `MCP_ANALYSIS_IDLE.wait()` chặn cứng bằng vòng lặp `wait(0.5)` có kiểm tra `PIPELINE_CANCEL_EVENT` (nút **Dừng ngay** ăn tức thì) và cập nhật thông điệp thật theo % tiến độ Tách Ảnh Đẹp.
  - `_start_album_job()` khởi tạo `status="queued"` nếu `PIPELINE_STATE["running"]` hoặc `MCP_ANALYSIS_IDLE` đang bận.
- **Frontend (`scripts/webapp/static/index.html`):**
  - Thêm thẻ **`#pipeline-active-photo-card`** đầu `#pipeline-stepper` (PC & iPhone): hiện `%` thật, lời nhắn, thanh tiến độ, nút **`⏸️ Nhường sau clip này`** (khi `source="queue"`) và **`Xem Tab Ảnh →`**; ẩn thanh tiến độ & 5 bước video thừa khi chỉ có tách ảnh đang chạy.
  - Nút header `#btn-one-click-mp4` trung thực theo 5 trạng thái (`Tách ảnh (X%) · Chờ video`, `Đang tách ảnh (X%)`, `Thêm vào hàng đợi`, `Đang dừng`, `Tạo Video Auto`).
  - `#pipeline-active-job-info` hiện rõ **`🕒 Chờ tách ảnh xong · Video sắp chạy: ...`** thay vì `⏳ Đang khởi chạy pipeline...`.
  - Tab 7 hỗ trợ trạng thái `queued` (thanh amber + nút **`✕ Hủy chờ`**), `#pipeline-live-queue` chỉ hiện các mục tách ảnh `queued` (không lặp mục `running` đã ở thẻ chính).
  - `pollPipelineStatus()` tự theo dõi tiếp khi `active_photo_job` đang chạy hoặc còn mục `photo_queue` và thông báo hoàn tất khi kết thúc.
- **Kiểm thử:** `py_compile` = **0**, `node --check` = **0**, `unittest` (`test_pipeline_smoke.py` + `test_pipeline_state_recovery.py` + `test_album_reactions.py` + `test_mcp21.py`) = **134/134 OK** (`26.95s`). Playwright 3 kịch bản (`1280×800`, `390×844`, `320×568`): `0` lỗi console, thẻ `#pipeline-active-photo-card` và `#pipeline-live-queue` vừa khít (`cardRight: 1251 / 365 / 295`).

---

## Đột Phá Retention 2026: Live Stakes Tracker + RGB Glitch-Stutter + Social Toast (`cue_version: 55`)

- **Live Stakes / Running-Gag Tracker (`remotion_studio/src/templates/vlog/VlogStakesTracker.tsx`, `Root.tsx`, `types.ts`, `scripts/longform_vlog.py`):**
  - Hiển thị góc trên-phải (đối diện HUD kênh góc trên-trái) tối đa **3 cột mốc** xuyên suốt video (16% / 50% / 80% thời lượng), gồm nhãn vibe (`VIBE_STAKES_TRACKERS`: `ĐỘ BẤT ỔN`, `MANH MỐI`, `TỈ SỐ PHE`, `CHẤM ĐIỂM`, `HÀNH TRÌNH`...), giá trị bật lò xo, và thanh tiến độ chạy từ `prevPct → targetPct` với hiệu ứng overshoot.
- **RGB Glitch-Stutter (`scripts/longform_vlog.py`):**
  - Mở rộng `camera_fx` thêm `"rgb_glitch"` và tự nâng tối đa 3 cú SFX twist (`vine_boom`, `record_scratch`, `suspense_sting`, `dramatic_boom`) trên vibe sôi nổi/bí ẩn thành `rgb_glitch_wins` (`0.24s`). Áp native FFmpeg **`rgbashift=rh=-8:bh=8:gv=2:enable='between(...)'`** (`FFMPEG_RGBSHIFT_RC=0`).
- **Frosted Social Toast Popup (`VlogStickerOverlay.tsx`, `types.ts`, `scripts/longform_vlog.py`):**
  - Thêm biến thể `'social_toast'` dạng thông báo kính mờ kiểu iOS/TikTok trượt từ đỉnh màn hình, hiển thị tối đa **2 lần** tại các khoảnh khắc `pop_text` đắt giá (`ui_v: 15`). Tăng `cue_version: 54 → 55`.

---

## Motion Tiêu Đề & Chương 2025–2026 + Xóa Double-Intro Flash (`cue_version: 54`)

- **Loại bỏ flash intro kép (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - Khi `overview_window` đã bật `VlogHookTitle` ở 0–3.6s, `_eff_skip_intro = bool(skip_intro_overlay) or _has_ov_hook` sẽ bỏ qua `VlogIntro` `2.1s` ngay phía sau để đi thẳng mượt mà sang nội dung & Chương 01 (giữ nguyên `VlogIntro` khi tắt Overview). Tăng `VlogHookTitle ui_v: 4 → 5`, `VlogChapterCard ui_v: 3 → 4`, `cue_version: 53 → 54`.
- **`VlogHookTitle.tsx` (`ui_v: 5`):**
  - **Word-by-Word Elastic Stagger Pop** (`spring` lệch `2–3` frame/từ); tự nhận diện **từ khóa đỉnh** (sau dấu `:`, chứa `?!`/số, hoặc từ cuối) với treatment riêng cho cả **8 vibe** (`meme_pop` pill nghiêng + viền trắng + cọ cong SVG `strokeDashoffset`, `case_file` highlight đỏ neon, `cinema_trailer` slow push-in + chữ vàng, `debate_vs` chia phe Đỏ/Xanh, `foodie_guide` highlight bút dạ quang, `travel_stamp` tem hộ chiếu đóng cộp, `a24_minimal` blur-to-sharp + giãn tracking, `podcast_warm` equalizer 5 thanh + glow ấm).
  - Bổ sung **glossy diagonal light sheen** (frame `8..28`) và **capsule phụ đề kính mờ** để chữ luôn nổi rõ trên cảnh sáng/rối.
- **`VlogChapterCard.tsx` (`ui_v: 4`):**
  - Đẩy `top` xuống `82px` (16:9) / `148–162px` (9:16) để né hoàn toàn HUD góc trên-trái.
  - Animation phân tầng (số chương bật lò xo trước → chữ mở `clipPath` ngang → phụ đề fade → sheen lướt chéo), `backdropFilter: blur(12px)`, hard offset shadow cho `comic_pop`, và chấm đỏ REC nhấp nháy cho `detective_noir`.

---

## AI Golden Moment Finder + HUD Tiếng Việt Có Dấu + `auto_render_360p=True` (`cue_version: 53`)

- **AI Must-Keep Golden Moment Finder (`scripts/golden_moments.py`, `scripts/longform_vlog.py`, `scripts/webapp/app.py`, `scripts/webapp/static/index.html`):**
  - `extract_must_keep_hints()` & `find_golden_moments()` bắt cụm yêu cầu trong mô tả, đối chiếu không dấu + có dấu (unigram/bigram) trên lời thoại Whisper và **tự nối dài cửa sổ khi có đoạn hát/nhạc (`melody`) liền sau** (tối đa 15s) để giữ trọn cả pha setup + đáp trả/hát. Hỗ trợ `ai_selector_fn` semantic fail-soft.
  - **Bảo vệ xuyên suốt 5 bước:**
    1. **Timeline (`build_longform_timeline_plan`):** khôi phục clip nếu bị gắn `is_trash`, thay mảnh cắt chung trùng lặp bằng đoạn `must_keep_golden: True` nguyên vẹn, miễn trừ khỏi vòng lặp cắt bớt thời lượng, và ưu tiên đưa lên mở đầu `trailer_montage`.
    2. **Kịch bản (`generate_longform_chapter_script`):** cấm viết lời AI đè khung `[tl_start → tl_end]`, chỉ viết câu dẫn trước và câu phản ứng sau.
    3. **Giọng đọc (`build_longform_voice_and_srt`):** đưa vào `measured_original_speech` & `protected` để tránh cả AI voice lẫn SFX đè lên.
    4. **Remotion Overlay:** gắn thẻ gọn `🎙️ ÂM GỐC ĐẮT GIÁ` (`context_note`, góc trên-phải).
    5. **FFmpeg Audio (`render_longform_ffmpeg_vlog`):** đẩy vào nhánh `direct` (giữ nguyên âm gốc 100%) và `bgm_drop_wins` để nghe rõ từng chữ/giọng hát.
  - Thêm `golden_note_hash` vào `timeline_signature` và 1 dòng mẹo dưới `#longform-topic-note`.
- **3 Fix Nhỏ Từ Kiểm Toán Clip YEP Mới (`1798252223` / `1798253924`):**
  1. Đổi `default_hud_tag` của 15 vibe sang **tiếng Việt có dấu** (`POV · HỘI BẠN`, `CHECK SỰ THẬT`, `HỒ SƠ BÍ ẨN`...) và ưu tiên `BeVietnamPro-Black.ttf` trước `Oswald-Bold.ttf` (`FFMPEG_VN_HUD_RC=0`).
  2. Siết `_VLOG_LOTTIE_KW_RULES`: `cake` (`1f382`) chỉ khớp `"bánh kem"`, `"bánh ngọt"`, `"sinh nhật"`, `"thổi nến"`, `"cắt bánh"`; tách từ đồ ăn sang `yum` (`1f60b`).
  3. Đổi mặc định `OneClickPipelineReq.auto_render_360p = True` ở `app.py` để UI/API/MCP luôn tự tạo bản 480p sau khi xuất 4K. Tăng `cue_version: 52 → 53`.

---

## AI Voice Doctor + Mastering `-14 LUFS` + Die-Cut Sticker + Kinetic Text (`cue_version: 52`)

- **AI Voice Doctor (`scripts/voice_doctor.py`, `scripts/webapp/app.py`, `scripts/webapp/static/index.html`):**
  - Chấm điểm `0–100` (duration, LUFS `ebur128`, peak clipping, SNR, khoảng lặng đầu/đuôi, độ sạch `ref_text`) kèm cache `03_voice_clone/voice_audit_cache.json`.
  - Sao lưu 1 lần bản gốc vào `03_voice_clone/voices/_orig_backup/` (đã loại khỏi `list_voice_profiles()`) trước khi áp `highpass=f=85`, `afftdn` nhẹ khi cần, cắt lặng thích ứng, cắt cửa sổ `9.5s` sạch nhất khi mẫu `> 13s`, `loudnorm=I=-14:TP=-1.0:LRA=7,alimiter=limit=0.89`, và làm sạch `ref_text`.
  - Thêm `POST /api/voice/profiles/{audit,optimize,restore}`, mặc định `auto_optimize=True` khi trích/tải/ghi âm giọng mới; hiển thị badge điểm chất lượng + nút **`✨ AI Tối ưu`** và **`↩️ Gốc`** trên từng thẻ giọng Tab 2.
- **Mastering & Emotion Tags (`scripts/voice_engine.py`, `scripts/longform_vlog.py`):**
  - Mở rộng `VIENEU_EMOTION_TAG_RE` để lọc sạch các thẻ cảm xúc ElevenLabs v3 (`[gasps]`, `[chuckles]`, `[whispering]`, `[smacks lips]`, `[laughing]`, `[giggles]`, `[awkward laugh]`, `[clears throat]`...).
  - Thêm `loudnorm=I=-14:TP=-1.0:LRA=7,alimiter=limit=0.89` vào bước mastering giọng chính Vlog.
- **Nâng cấp Hiệu ứng Tham chiếu Video Viral (`remotion_studio/src/`):**
  - `VlogSpeakerBadge.tsx` (`ui_v: 9`): viền trắng **Die-Cut Sticker** cho ảnh PNG custom + huy hiệu `!`/`✦` bật nảy.
  - `KaraokeSubtitles.tsx`: tự nhấn **Neon Glow + Slanted Highlight Box** (`rotate(-2deg)`, `scale(1.14)`) cho từ khóa đắt giá / cảm thán.
  - `VlogHookTitle.tsx` (`ui_v: 4`): thêm dấu `!` đỏ & `✦` vàng bật nảy hai bên `meme_pop`.
  - `VlogIntro.tsx` (`ui_v: 5`) + `types.ts`: thêm layout **`kinetic_grid_meme`** (nền lưới tối + khung ảnh/badge viền trắng + hộp chữ nghiêng). Tăng `cue_version: 51 → 52`.

---

## AI Showrunner Mode & 15 Kênh Độc Bản (`cue_version: 51`)

- **Vibe Showrunner Bibles (`scripts/style_dna.py`):**
  - Thêm `VIBE_SHOWRUNNER_BIBLES` phủ đủ **24/24** vibe (15 vibe chủ lực có `default_hud_tag` duy nhất không trùng): `channel_archetype`, 3 `salt_mechanics` sắc nét, `forbidden_cliches`, `default_hud_tag`, `hook_style`, `cinema_bars`.
  - Thêm `get_vibe_showrunner_bible()` và `format_vibe_showrunner_prompt_block()` dùng chung cho cả Vlog (`longform_vlog.py`) và Video Ngắn (`app.py`).
- **8 Kiểu `VlogHookTitle` Độc Bản (`remotion_studio/src/templates/vlog/VlogHookTitle.tsx`, `types.ts`):**
  - Hỗ trợ đủ 8 phong cách kênh: `meme_pop`, `case_file`, `cinema_trailer`, `debate_vs`, `foodie_guide`, `travel_stamp`, `a24_minimal`, `podcast_warm` kèm `channelBadge` (`ui_v: 3`).
- **AI Showrunner Trực Tiếp & Hiệu Ứng Master (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - Đa dạng hóa `subtitle_style` mặc định: `vlog_genz → mint_nature`, `detective_mystery`/`movie_recap → cinema_box`, `couple_podcast → editorial_clean`, `pov_comedy`/`couple_debate → highlight_bold`.
  - AI trả trực tiếp `channel_direction` (`hud_tag`, `hook_style`, `running_gag`), per-block `camera_fx` (`punch_zoom`, `dramatic_bw`, `flash_impact`), và `overlay_card` (`rating_card`, `vs_scoreboard`, `context_note`) — **0 lượt AI phụ**.
  - `render_longform_ffmpeg_vlog()` áp dụng `hue=s=0:enable='between(...)'` (đen trắng kịch tính, tối đa 3 pha), `eq=brightness=0.28:enable='between(...)'` (chớp sáng punchline, tối đa 4 pha), viền điện ảnh 6% cho 16:9 (`cinematic_deep`, `movie_recap`, `docu_natgeo`), và HUD kênh riêng xuyên suốt ngoài `ov_win` (đã fix ngoặc đơn biểu thức `enable` cho chấm đỏ REC). Tăng `cue_version: 50 → 51`.
- **Short-Form AI Showrunner (`scripts/webapp/app.py`, `scripts/remotion_renderer.py`):**
  - Nhúng `format_vibe_showrunner_prompt_block()` vào `_build_three_option_planner_prompt()`; cho phép `ProductProofCard` nhận `ai_proof_usps` và `ai_proof_badge` (luôn lọc qua `sanitize_banned_text`).
- **Kiểm thử:** `remotion_studio` `npx tsc --noEmit` = **0**, `FFMPEG_TEST_RC=0`, `scripts/test_pipeline_smoke.py` = **36/36 OK**, `scripts/test_mcp_v2.py` + `scripts/test_mcp21.py` = **76/76 OK**.

---

## Mở Khóa Sáng Tạo & Tận Dụng 100% Tài Nguyên (`cue_version: 50`)

- **BGM 46/46 & SFX 24/24 (`scripts/longform_vlog.py`):**
  - Bổ sung `bgm_tropical_house.wav` vào `travel_vlog`/`vlog_genz` và `bgm_lifestyle_skincare_silk.wav` vào `food_cafe`/`couple_podcast` → **46/46** BGM trên đĩa đã được kết nối.
  - Bổ sung `cash_register` (`rpg_quest`) & `notification` (`creative_internet`, `field_report`) vào `VIBE_SFX_PROFILES` → **24/24** SFX trên đĩa đã được kết nối.
- **Sửa & Mở Rộng Auto-Enrich Sticker Short-Form (`scripts/remotion_renderer.py`):**
  - Thay 3 stem không tồn tại trên đĩa (`1f35c`, `2615`, `1f4f8`) bằng stem thật và mở rộng `_SHORT_STICKER_KW_RULES` lên **24 nhóm từ khóa tiếng Việt** đã xác minh 100% tồn tại trong `assets/lottie_stickers/`.
  - Nới `_enrich_short_sticker_events()`: `max_events=8` (`rich`/`meme`) / `6` (khác), `min_gap_sec=2.3` (`rich`/`meme`) / `2.8` (khác).
- **Gỡ Chốt Chặn Sáng Tạo & AI Đạo Diễn Trực Tiếp (`scripts/longform_vlog.py`, `scripts/webapp/app.py`):**
  - Thêm `_VALID_STICKER_MOTIONS`, `_VLOG_LOTTIE_KW_RULES` (22 nhóm stem đã xác minh) và `_enrich_vlog_director_cues()` tự lấp Lottie sticker cho câu vui trên vibe năng lượng (tắt trên `cinematic_deep`, `retro_nostalgia`, `docu_natgeo`, `couple_podcast`).
  - Giao `sticker_motion`, `comic_burst` và mở rộng `sfx_mood` (`whoosh_impact`, `tape_rewind`, `cash_register`, `notification`) ngay trong `narration_blocks` Bước 2 (0 lượt AI phụ).
  - Step 4 `3c`/`3d`: tách `card_blocked` khỏi `speaker_busy` để tự **lật góc đối diện** thay vì bỏ sticker khi có nhân vật nói; cho phép `dir_lottie` + `dir_pop` cùng xuất hiện ở 2 góc đối diện (thêm chốt chặn `_pop_hits_spk` để `dir_pop` không đè badge nhân vật đang nói); nâng `max_dir_stickers` (`pov_comedy`/`vlog_genz`/`couple_debate`/`creative_internet`: `28`, `movie_recap`/`rpg_quest`: `22`, `detective_mystery`: `18`), `_dir_stk_cap` (`5/14/22/28`), `_dir_stk_gap` (`2.0/2.8/4.2s`), `_special_fx_cap` tỉ lệ theo thời lượng (`8..14` cho `rich`/`meme`), `_burst_placed <= 3` ưu tiên `comic_burst` của AI. Tăng `cue_version: 49 → 50`.
- **Kiểm thử:** Thêm `test_creative_unlock_all_assets_and_vlog_sticker_enrichment`; **`scripts/test_pipeline_smoke.py` = 35/35 OK**, **`scripts/test_mcp_v2.py` + `scripts/test_mcp21.py` = 76/76 OK**.

---

## Channel Identity Mỗi Vibe = 1 Kênh Riêng + 5 Fix Chất Lượng Clip YEP

- **Mỗi Vibe = 1 Kênh Riêng Độc Lạ (`scripts/style_dna.py`, `scripts/remotion_renderer.py`, `scripts/longform_vlog.py`):**
  - **Short Kiếm Tiền (`SHORT_VIBE_CHANNEL_IDENTITIES`):** Tách hẳn theme, màu phụ đề karaoke, layout (`top_banner`/`card_blur`/`full`), color preset, màu/badge `ProductProofCard`, BGM pool và SFX mở đầu/CTA riêng biệt cho `shop_truth_bomb`, `shop_result_first`, `shop_pain_solution`, `shop_compare_test`, `shop_koc_review` (+ fallback `shop_flash_deal`, `shop_beauty_clean`).
  - **Vlog (`VIBE_VISUAL_SIGNATURES` + `VIBE_DUO_PALETTES`):** Bổ sung `intro_pool` đặc trưng (nối thẳng vào `_intro_layout`), cặp màu nhận diện `duo_palette` riêng biệt (`couple_debate` Đỏ/Xanh, `detective_mystery` Vàng/Xám, `movie_recap` Đỏ/Vàng, `cinematic_deep` Trắng ngà/Bạc, `travel_vlog` Xanh biển/Vàng, `food_cafe` Cam/Hồng, `vlog_genz` Tím/Cyan, `couple_podcast` Hổ phách/Hồng...), và bật `suppress_pop_text=True` cho `couple_podcast`.
- **5 Fix Thực Tế Từ Kiểm Toán `VLOG_128s_16x9_4K_comedy_1798214649.mp4`:**
  1. Cắt khoảng lặng 7.04s sau Hook: `narration_coverage.py` & `longform_vlog.py` rút `safe_start: 4.4 → 2.3s`, `safe_end: 5.2 → 3.5s` cho `tight`/`nonstop`; `build_longform_timeline_plan()` kẹp `ov_target <= 3.6s` trên vibe nhanh.
  2. Tăng độ phủ lời `nonstop` (từ `68%` lên vùng xanh `78–92%`): `word_multiplier: 4.0 → 4.45`, `blocks_per_chap: 14 → 15`.
  3. **Ambient Blur Backdrop** cho clip dọc trong khung `16:9` (`portrait_landscape_mode = "fit"`): thay `pad=black` bằng `split=2[bg][fg]` + `boxblur=24:2,eq=brightness=-0.16:saturation=0.85` (đã test FFmpeg thật trên `DJI_20261218_152705_907_video.MOV` → `RC=0`).
  4. Chặn badge nhân vật đè Chapter Card (`01:30`): sửa `speaker_card_blocked` từ `place_t + 2.8` lên `max(0.0, place_t - 0.15), place_t + 3.65, "left"`.
  5. Sửa cắt chữ tràn mép trái `free_pop` (`01:52`/`01:55` trong `VlogStickerOverlay.tsx`): kẹp `sx >= 165–185px`, đặt `maxWidth: 280/220`, `whiteSpace: 'normal'`, `wordBreak: 'break-word'`; tăng `ui_v: 14` và `cue_version: 49`.
- **Kiểm thử:** `FFMPEG_RC=0`, `remotion_studio` `npx tsc --noEmit` = **0**, `scripts/test_pipeline_smoke.py` = **34/34 OK**, `scripts/test_mcp_v2.py` + `scripts/test_mcp21.py` = **76/76 OK**.

---

## MCP 2.10 · 3 SFX Viral Mới + ProductProofCard + Closed-Loop Performance Analytics

- **3 SFX Viral Mới (`scripts/generate_audio_assets.py`, `scripts/longform_vlog.py`, `scripts/remotion_renderer.py`):**
  - Thêm `make_cash_register()` (`sfx_cash_register.wav` cho CTA giỏ hàng TikTok Shop/Shopee), `make_tape_rewind()` (`sfx_tape_rewind.wav` cho chuyển cảnh `shop_result_first` / `flash_forward`), và `make_whoosh_impact()` (`sfx_whoosh_impact.wav` cho Hook 0–3s). Đã sinh đủ 3 file WAV thực tế vào `06_assets_audio/` và bổ sung vào `VIBE_SFX_PROFILES` + danh sách `sfx_mood` hợp lệ.
- **ProductProofCard & Hook Light Sweep (`remotion_studio/src/components/ProductProofCard.tsx`, `types.ts`, `TikTokComposition.tsx`, `scripts/remotion_renderer.py`):**
  - Tạo `ProductProofCard.tsx` hiển thị kính mờ gọn góc trên-trái giữa clip (`34%..56%`, tối đa `3.2s`, né Hook 0–4s & CTA 3.6s cuối), gồm badge (`✓ ĐIỂM NỔI BẬT` / theo vibe) + tên ngắn + tối đa 2 gạch đầu dòng USP đã xác nhận từ `brand_brief` (tự lọc `banned_list`, tắt hẳn với story/vlog).
  - Thêm **Procedural Hook Light Sweep** pure CSS (frame `0..14`, `0.0..0.45s`, không cần file `.mp4` ngoài) ở đầu video bán hàng.
- **Closed-Loop Performance Analytics (`scripts/performance_loop.py`, `scripts/webapp/app.py`, `scripts/mcp_server/*`, `scripts/webapp/mcp_tasks.py`):**
  - Lưu atomic tại `channel_performance_log.json` (tối đa 500 bản ghi), chấm điểm `0..100` từ `watch_ratio` (45đ), `ctr_pct` (30đ), `log10(views+1)` (15đ) và `orders` (10đ).
  - Nối ngược vào `pick_hook_formula()` (`longform_vlog.py`), `pick_short_creative_pack()` (`style_dna.py`), và `review_summary` của `propose_production_plan` (`production.py`).
  - Thêm REST `GET/POST /api/analytics/performance` và 2 tool MCP 2.10: **`get_performance_insights`** (read-only theo `history`) & **`record_video_performance`** (write theo `control & history`, `AUTO_SCOPES`). Nâng `schema_version` lên `"2.10"`.
- **Kiểm thử:** `remotion_studio` `npx tsc --noEmit` = **0**, `scripts/test_pipeline_smoke.py` = **33/33 OK**, `scripts/test_mcp_v2.py` + `scripts/test_mcp21.py` = **76/76 OK** (`writes: 26→27`, tổng tool `46→48` / `63→65`).

---

## MCP 2.9 · Duyệt Lô Nhiều Project + Tinh Gọn 15 Vibe + Chữ Ký Thị Giác + Policy Guard Shop/Shopee

- **MCP 2.9 Batch Review & Execute (`scripts/mcp_server/production.py`, `managed.py`, `catalog.py`, `scripts/webapp/mcp_tasks.py`):**
  - Mở rộng `propose_production_plan` nhận `project_ids` (1–10) hoặc `all_ready=true` → trả 1 bảng gọn (`review_summary`, `batch_table`, `jobs_payload`).
  - Thêm tool ghi **`start_batch_production`** (`REMOTE` + `AUTO_SCOPES=("control", "projects")`): duyệt **1 lần duy nhất** trên PC (hoặc tự chạy ở chế độ autonomous), xác minh `batch_digest` trước khi xếp hàng loạt và chống trùng theo `idempotency_key`. Nâng `schema_version` lên `"2.9"`.
- **Tinh gọn 24 → 15 Vibe Chủ Lực (`scripts/style_dna.py`, `scripts/webapp/static/index.html`, `scripts/mcp_server/catalog.py`):**
  - Giữ `core=True`: `learned_dna` + **5 Shop** (`shop_truth_bomb`, `shop_result_first`, `shop_pain_solution`, `shop_compare_test`, `shop_koc_review`) + **9 Vlog** (`pov_comedy`, `vlog_genz`, `couple_debate`, `couple_podcast`, `travel_vlog`, `food_cafe`, `detective_mystery`, `movie_recap`, `cinematic_deep`).
  - 9 vibe ngách/trùng (`core=False`) gắn `data-vibe-archived="1"` trên UI (ẩn khi chọn mới nhưng vẫn hiển thị nếu project cũ đang dùng) và lọc khỏi `get_app_knowledge(topic="vibes")`. Không xóa cứng khỏi backend.
- **Chữ ký thị giác riêng cho 16/16 Vibe Vlog (`scripts/longform_vlog.py`):**
  - Thêm `VIBE_VISUAL_SIGNATURES` kiểm soát `suppress_pop_text` (tắt hẳn chữ bay meme cho `cinematic_deep`/`retro_nostalgia`), `max_dir_stickers`, `max_bgm_drops` (`0` cho vibe trầm/tài liệu, `3` cho vibe sôi nổi/kịch tính) và `photo_frame_pool` đặc trưng theo từng vibe.
- **Siêu Chuyển Đổi TikTok Shop & Shopee Video (`scripts/style_dna.py`, `scripts/webapp/app.py`, `remotion_studio/src/TikTokComposition.tsx`):**
  - Thêm `_PLATFORM_RISK_PATTERNS` + `policy_risks` + `platform_ready` vào `audit_short_conversion_script()` (chặn cụm dễ bị bóp reach/vi phạm: `trị dứt điểm`, `chữa khỏi 100%`, `rẻ nhất thị trường`, `duy nhất hôm nay`, `đặc trị`, `thần dược`, và nhắc tên sàn đối thủ để re-up mượt cả 2 sàn).
  - Sửa `showCartPointer` trong `TikTokComposition.tsx`: hiển thị mũi tên chỉ giỏ hàng 3.6s cuối trên mọi video bán hàng có `stickerDensity !== 'off'` (trước đây chỉ hiện ở `'rich'`), tự ẩn với theme vlog/story.
- **Kiểm thử:** `remotion_studio` `npx tsc --noEmit` = **0**, `node --check` = **0**, `scripts/test_pipeline_smoke.py` = **32/32 OK**, `scripts/test_mcp_v2.py` + `scripts/test_mcp21.py` = **74/74 OK** (`writes: 25→26`, tổng tool `45→46` / `62→63`).

---

## MCP 2.8 · Luồng "Review & Chốt" Cho ChatGPT + Đồng Bộ 24 Vibe

- **MCP `propose_production_plan` (`scripts/mcp_server/production.py`, `managed.py`, `catalog.py`, `intent.py`):**
  - Công cụ chỉ đọc (`projects=True`, không cần `control`): tự đọc clip thô, cache độ dài/tỉ lệ, `brand_brief.json`, `longform_config.json` đã lưu và trả `recommended_options` + `alternative_option` + `review_summary` (tối đa 5 dòng tiếng Việt) để người dùng chỉ cần **Review & Chốt** qua chat rồi mới chạy `preview_production` → `start_production_job`.
  - Cập nhật `production.resolve()` cho `long_vlog` tự kế thừa cấu hình riêng của project (`voice_preset`, `secondary_voice_preset`, `dual_voice_mode`, `speaker_*`, `dialogue_guests`, `opening_catchphrase`, `photo_cards`, `overview_mode`, `overview_hook_style`, `disclaimer_*`, `content_vibe`, `aspect_ratio`, `quality_preset`, `target_duration_sec`, `pacing_preset`, `speaker_badge_style`, `expressive_voice_mode`, `raw_speech_pops`) khi không truyền trong `opts`; tự loại `dialogue_guests` kế thừa nếu `opts` tắt chế độ đối thoại hoặc thiếu giọng phụ khác giọng chính.
  - Đồng bộ schema công khai `catalog.SAFE`, `managed.FIELDS`, `intent.EXTRA` (`overview_mode`, `overview_hook_style`, `opening_catchphrase`, `short_content_mode`, `disclaimer_enabled`, `disclaimer_text`), nâng `schema_version` lên `"2.8"` và cập nhật `TOPICS["workflow.long"]`, `workflow.short`, `changelog`.
- **Đồng bộ 24 Vibe & Tối ưu Hook/Viral (`scripts/style_dna.py`, `scripts/longform_vlog.py`, `scripts/webapp/app.py`, `scripts/webapp/static/index.html`):**
  - Thêm `hook_3s` và `retention_rule` đặc thù đúng sắc thái cho toàn bộ **24/24 vibe** trong `CONTENT_VIBE_PRESETS`; nối thẳng vào prompt short-form (`_build_three_option_planner_prompt`) và long-form (`extra_teaser_rules`), đồng thời tự hiển thị trong `get_app_knowledge(topic="vibes")`.
  - Mở rộng `HOOK_FORMULAS` từ **4 → 8** công thức (`sensory_immersion`, `mystery_question`, `relatable_confession`, `stakes_challenge`), thêm `VIBE_HOOK_POOL` phủ đủ **16/16 vibe Vlog**, cập nhật `pick_hook_formula()` lọc theo pool đúng tone trước khi xoay vòng chống lặp, và thêm quy tắc **Curiosity Bridge / Open Loop** giữa các chương.
  - Bổ sung `shop_truth_bomb` và `shop_result_first` vào `shortStyleSuggestions` và `galleryVibeShortLabel` trong `scripts/webapp/static/index.html`.
- **Kiểm thử:** `node --check` pass (`0`), `scripts/test_pipeline_smoke.py` pass **31/31** (thêm `test_all_24_vibes_synced_with_hooks_and_ui`), `scripts/test_mcp_v2.py` + `scripts/test_mcp21.py` pass **72/72** (thêm `test_propose_production_plan_and_new_options`, cập nhật đếm read-only tool `44→45` / `61→62`).

---

## 4 Trụ cột Siêu Nâng Cấp (Hook · Sáng tạo · AI Hiểu Nội Dung · Sticker · Kiếm Tiền)

- **Anti-Repetition Creative Diversity (`scripts/longform_vlog.py`, `scripts/style_dna.py`):** Thêm `_creative_diversity_history.json` giúp `pick_hook_formula()` và `pick_pov_angle()` tự loại trừ 3 công thức vừa dùng gần nhất; thêm `SHORT_SHOP_HOOK_ANGLES` (6 góc chuyển đổi VN/Global 2025–2026) và `pick_short_creative_pack()` ép 3 phương án `opt1/opt2/opt3` luôn khác góc hook.
- **Conversion Quality Gate (`scripts/style_dna.py`):** Thêm `audit_short_conversion_script()` chấm điểm mở đầu/thương hiệu/CTA giỏ hàng góc trái và tự nối mượt `cta_default` nếu thiếu CTA bán hàng.
- **Deep Visual & Context Grounding (`scripts/webapp/app.py`, `scripts/longform_vlog.py`):** Truyền `04_workspace/loi_thoai_goc.md` (nếu có) và ép AI đối chiếu 1-1 chi tiết thật trong khung hình (màu sắc, thao tác tay, biểu cảm, đồ vật) để viết thoại & chọn sticker đúng ngữ cảnh.
- **Tận dụng kho 434 Lottie Sticker cho Short-Form (`scripts/remotion_renderer.py`, `remotion_studio/src/components/ShortVideoStickers.tsx`):** Thêm `_enrich_short_sticker_events()` tự quét từ khóa tiếng Việt theo timestamp thật (khoảng cách tối thiểu `2.8s`, né giữa mặt/phụ đề); mở rộng `fallbackStems` từ 6 lên 16 stem và xoay offset theo hash tiêu đề video.
- **Unit tests (`scripts/test_pipeline_smoke.py`):** Thêm 3 test mới (`test_short_creative_pack_and_conversion_audit_appends_missing_cart_cta`, `test_enrich_short_sticker_events_matches_vietnamese_keywords_with_spacing`, `test_longform_hook_and_pov_anti_repeat_rotation`).

---

## Sửa lỗi `_fast_vibe` UnboundLocalError & khoảng trống mất tiếng đầu clip

- **`scripts/longform_vlog.py`:** Khởi tạo `_fast_vibe` một lần duy nhất trước vòng lặp `for ch_pos, ch in enumerate(chapters_all)` (xóa gán lặp bên trong `if len(slot_cfgs) > 1 or slot_cfgs[use_slot]["engine"] == "f5_tts":`) để sửa triệt để `UnboundLocalError: cannot access local variable '_fast_vibe'` trên các project chạy 1 giọng Edge-TTS (`202611_sinh_nhat_ku_bo`, `202611_Nha_Vuon_My_Loc`).
- **Chặn khoảng ngắt đầu chương (`scripts/longform_vlog.py`):** Với `b_idx_c == 0` và `ch_idx not in (0, 999)` (nhánh không có `has_visual_anchor`), kẹp `anchor_t = min(anchor_t, win_st + min(1.8, 0.08 * ch_span))` để AI đặt `offset_ratio` lớn không đẩy câu đầu Chương 1 ra quá `15s` gây lỗi chốt chặn ở `202611_phuoc_hai_xem_dat_cung_mom` (kể cả sau khi `narration_windows` chừa `4.4s` cho intro title).
- **Unit test (`scripts/test_pipeline_smoke.py`):** Thêm `test_single_edge_voice_overview_no_fast_vibe_unbound_and_no_opening_gap`.

---

## Siêu nâng cấp 2 thể loại: Kiếm Tiền (Gắn Giỏ Hàng) & Vlog (Tăng Follow)

- **Vlog 1p / 1p30s & Retention Blueprint (`scripts/longform_vlog.py`):** Mở khóa `eff_target = max(55.0, min(1200.0, ...))` trong `build_longform_timeline_plan()`; tự chia `2` chương cho `≤ 75s`, `2–3` chương cho `76–105s`, `3–6` chương cho vlog dài; bổ sung block `CHẾ ĐỘ SHORT-VLOG SIÊU HOOK (60–90s)` (Cold Open + Open Loop 0–3s, Pattern Interrupt mỗi 10–14s, Mid-Video Micro-Hook đầu Chương 2, Payoff + Follow/Comment Trigger cuối clip) và `RETENTION & FOLLOW GROWTH` cho vlog dài.
- **Video Ngắn Kiếm Tiền / Gắn Giỏ Hàng (`scripts/style_dna.py`, `scripts/webapp/app.py`):** Thêm 2 vibe Affiliate chuyển đổi cao (`shop_truth_bomb`: Vạch trần / Đừng mua nếu chưa biết; `shop_result_first`: Kết quả trước · Setup sau); bổ sung block `CÔNG THỨC SIÊU HOOK TIKTOK SHOP VN & GLOBAL (2025–2026)` vào `_build_three_option_planner_prompt()` (4 kiểu 3s Hook, thân bài Show-Don't-Tell + xử lý rào cản, CTA giỏ hàng góc trái + rủ follow, cấm bịa giá/ưu đãi ngoài brief).
- **UI phân tách rõ 2 thể loại (`scripts/webapp/static/index.html`):** Đổi `#cat-btn-short` thành `💰 Video Ngắn Kiếm Tiền · Gắn Giỏ Hàng (15–90s)` và `#cat-btn-long` thành `🎬 Vlog Kể Chuyện · Tăng Follow (1p · 1p30s · 2–20p)`; thêm 2 mốc `60s` & `90s` vào `#longform-duration-sec`; thêm 2 vibe `shop_truth_bomb` & `shop_result_first` vào `#auto-content-vibe`.

---

## Tổng kiểm toán & Tối ưu Toàn App (`/goal`)

- **Hiệu năng Backend (`scripts/webapp/app.py`):**
  - Thêm thread-safe cache theo `(resolved_path, mtime_ns, size)` cho `probe_media()` (tối đa 4096 mục): giảm `list_media_in_dir(51)` từ `3,453ms → 18.8ms` (**183x**), `list_voice_profiles(8)` từ `569ms → 7.3ms` (**78x**).
  - Thêm cache cho `_read_image_metadata()` và bỏ `ImageOps.exif_transpose()` decode toàn bộ pixel ảnh (chỉ đọc `im.size` + EXIF tag `274`): giảm `_list_project_source_images(108)` từ `2,234ms → 76.5ms` (chưa cache) và `24.2ms` (đã cache, **92x**).
  - Thêm `include_sources: bool = True` cho `/api/voice/status`, cập nhật `openAutoPipelineModal()` gọi `?include_sources=0` (giảm từ `5,344ms` xuống vài ms).
  - Thêm middleware `_smart_gzip_text_responses`: chỉ nén `text/html`, `application/json`, `text/javascript`, `text/css`, `image/svg+xml` ≥ 1KB và bỏ qua hoàn toàn `Range` / `video/*` / `audio/*` / `image/*` — giảm `GET /` từ `1.38 MB → 298 KB` (**-78.3%**), `/api/stickers` từ `138 KB → 11 KB` (**-92%**).
- **Sửa bug thực tế (`scripts/best_photos.py`):** Sửa `NameError: name 'small' is not defined` thành `frame_small` tại dòng 595 giúp MediaPipe CPU blink/jaw_open guard hoạt động trở lại bình thường.
- **Responsive toàn bộ 11 Tab (`scripts/webapp/static/index.html`):** Sửa 7 điểm tràn ngang ở Header Project bar, Tab 1 (SMB + Plate blur), Tab 2 (`v-save-dir` + `v-new-profile-name`), Tab 3 (DNA header), Tab 5 (`rm-bgm-track`) — đạt **11/11 Tab `scrollWidth === 320`** trên `320×568`, `390×844`, `1280×800` với `0` console error.
- **Độ bền, Tự dọn rác & UX Video iPhone (Wave 5–13):** Thêm `timeout` an toàn cho **100%** lệnh `subprocess.run` trên toàn bộ `scripts/*.py` và `scripts/webapp/*.py`; thêm `_ensure_image_thumb_jpeg()` (resize 560px JPEG q82 cache đĩa cho ảnh gốc > 250KB, giữ `?full=1` cho ảnh gốc) + `Cache-Control` cho `/api/projects/{pid}/image-thumb` (`3600s`) và `/api/projects/outputs/thumbnail` (`86400s`); thêm `_prune_stale_thumb_caches()` chạy daemon lúc startup tự dọn `.tmp`/`.part.mp4` > 24h và giới hạn 600 thumbnail/project; thêm `playsinline preload="metadata"` cho `#v-extract-player` & `#ws-draft-player`, tự pause video khác trong Kho Output khi play video mới, `loading="lazy" decoding="async"` cho lưới sticker/photo cards, dừng audio preview khi đóng modal, và tạm dừng vòng poll nền khi `document.hidden`.
- **Short-Form, Tab 11 & Remotion Studio (Wave 14–16):** Thêm `_link_or_copy()` trong `scripts/remotion_renderer.py` (dùng NTFS hardlink 0ms/0 byte khi sync clip, voice, BGM, SFX sang `remotion_studio/public/`, dọn `bgm.*` cũ và xóa file `.mp4` 0-byte/hỏng khi render lỗi); thêm `visibilitychange` tạm dừng animation Lottie ở Tab 11/Picker khi khóa màn hình iPhone; tối ưu `SharedLottieSticker.tsx` với fetch deduplication (`sharedLottiePending`), `structuredClone` và `React.memo`.
- **Kiểm thử & Chất lượng:** `remotion_studio` đạt `0` lỗi `tsc --noEmit`; bổ sung 4 test mới trong `test_pipeline_smoke.py` (`24/24 PASS`); đồng bộ các test cũ (`test_album_reactions.py`, `test_series_and_genz_hook.py`, `test_longform_cuts.py`, `test_longform_narration_alignment.py`, `test_longform_speaker_stickers.py`).

---

## Sửa thứ tự nạp giọng & Global Defaults

- **Khắc phục mất hiển thị cấu hình YEP (`index.html`):** Đưa bước tải `/api/voice/status` lên trước `syncLongformProjectsUi()` để `<select id="auto-tts-engine">` và `<select id="auto-secondary-voice">` có đủ option trước khi `applyModalConfigToDom()` gán giá trị; gọi `loadAutoPipelineDefaults(false)` rồi `await selectPipelineCategory()` để tránh race condition tăng `state.longformPageRequest` làm hủy apply cấu hình riêng của project.
- **Mặc định chung chuẩn cải tiến mới nhất (`global_pipeline_defaults.json`):** Loại bỏ 12 trường nhân vật/giọng đọc khỏi mặc định chung và giữ nguyên bộ thông số mới nhất (`4k`, `both`, `fit`, `flexible`, `pov_comedy`, `nonstop`, `vieneu`, `auto_mix`, `title_style: auto`, `subtitle_style: auto`, `color_palette: auto`, `ai_pop_sticker`, `meme`, `auto`, `rich`, `overview_enabled: true`, `disable_vibe_filter: true`).

---

## Tinh gọn Footer Modal, Nút `💾 Lưu Project này` & Cô lập 2 tầng cấu hình

- **UI gọn trên PC & iPhone (`index.html`):** Gỡ bỏ `#auto-footer-draft-btns` (`🧪 Test 45s`, `🎯 Chọn Phần ▾`, `⚡ Nháp 360p`), `#selective-draft-popover` và `#btn-inherit-proj1`. Đổi footer thành 2 hàng: hàng 1 (`Thêm tác vụ`, `Series`, `💾 Lưu Project này`, `⚙️ Mặc định chung`), hàng 2 (`Hủy`, `✅ Xác nhận & Bắt đầu Tạo Video`).
- **Tách 2 tầng dữ liệu (`index.html`):** Thêm `_PROJECT_SPECIFIC_KEYS` & `_stripProjectSpecificDefaults()` để `loadAutoPipelineDefaults()` và `saveAutoPipelineDefaults()` không lưu/nạp nhân vật, giọng đọc, khách mời, tiêu đề, brief, face/plate blur vào Global Defaults.
- **Lưu/Nạp độc lập từng Project (`index.html`):** Thêm `saveCurrentProjectConfig()` lưu đủ thông số kỹ thuật + nhân vật/giọng + brief + insert/overview/trailer vào `longform_config.json` của riêng project đang mở; bỏ `restoreAutoModalDraft()` cho `long_vlog`; sửa `ensureProjectConfigLoaded()`, `syncLongformProjectsUi()`, `applyModalConfigToDom()` và `_copyTechFieldsFromProj1()` để không bao giờ rò rỉ nhân vật hay DOM cũ từ project khác.

---

## Sửa lỗi Multi-Project, Sticky Project Pill & Nâng cấp UX Tab 7

- **Sticky Project Pill (`index.html`):** Thêm `<span id="auto-modal-active-proj-pill">` ngay trên header `#auto-pipeline-modal`, tự động cập nhật theo project đang chỉnh trong `renderMultiProjectPager()` (`📁 ${actIdx + 1}. ${name}`) để không bị lạc ngữ cảnh khi cuộn.
- **Chặn rò rỉ nhân vật & cấu hình khi chọn nhiều project (`index.html`):** Trong `ensureProjectConfigLoaded()`, loại bỏ các trường nhân vật/giọng đọc (`voice_preset`, `secondary_voice_preset`, `dual_voice_mode`, `dialogue_cast_balance`, `dialogue_persona`, `speaker_a_name`, `speaker_b_name`, `speaker_a_personality`, `speaker_b_personality`, `speaker_a_sticker`, `speaker_b_sticker`, `dialogue_guests`) khỏi `cleanBase` trước khi merge; đồng thời bỏ `captureCurrentModalConfig(selected[0].id)` và không truyền `firstCfg`/`p1Cfg` trong `syncMultiProjectPager()` / `syncLongformProjectsUi()`.
- **Nâng cấp UX Tab 7 (`index.html`):** Đổi layout sang `flex flex-col lg:grid lg:grid-cols-12` (`#bp-controls-col` + `#bp-gallery-col`), tự đưa Gallery lên đầu trên mobile (`order-first lg:order-none`) khi có ảnh; đưa nút `⭐ Video` ra hàng thao tác chính trên từng thẻ ảnh; lồng `#bp-queue` và Sổ tay Gu Ảnh AI vào `<details id="bp-options">`; gộp `#bp-review` và `#bp-cleanup` vào drawer `🛠️ Thao tác Album`.

---

## Tab 7 Ảnh Đẹp (`MediaPipe` + `Micro-Burst`) & Chỉnh Mở Đầu Video

- **Chất lượng Tách Ảnh Đẹp (`best_photos.py`):** Cài `mediapipe-1.5.0` trên CPU (`_analyze_face_expression()` dùng blendshapes `eyeBlinkLeft/Right`, `jawOpen` trừ điểm nhắm mắt/há miệng nói) và bật `Micro-Burst ±0.28s` (`burst_r = max(3, min(8, ...))`) khi xuất ảnh full-res.
- **Giao diện Tab 7 gọn (`index.html`):** Thu gọn thanh dung lượng ổ đĩa thành 1 dòng badge, thêm 3 Preset 1 chạm (`⚡ Nhanh · Local`, `⭐ Đẹp nhất`, `💎 Album 12`), đồng bộ tự động tắt AI Vision khi chọn `Nhanh`, gom cấu hình phụ vào `⚙️ Tùy chọn nâng cao`, thêm nút `⭐ Video` đưa thẳng ảnh vào `photo_cards`, tự cuộn xuống gallery trên mobile.
- **Mở đầu & `route_tracker` (`longform_vlog.py`, `VlogStickerOverlay.tsx`, `app.py`):** Chuyển `opening_catchphrase` sang câu đầu Chương 1 để giây 0 vào thẳng Hook; chuẩn hóa tốc độ `overview_hook` theo `_fast_vibe`; thêm `boxSizing: 'border-box'` + clamp `maxWidth` cho `route_tracker`; tăng `cue_version: 47 → 48`.

---

## Voice Mở Đầu `flash_cut`, Dời Badge Đầu Clip, Intro `2.0–2.3s` & Né Giữa Mặt

- **Voice ngay từ giây 0 (`longform_vlog.py`):** Bỏ điều kiện `and not is_flash_ov` để `overview_hook` (fallback `video_title`) luôn được đọc TTS trên đoạn `flash_cut`; hạ nhẹ `intro_bgm_v` khi `has_voice` để nghe rõ.
- **Không mất badge nhân vật đầu clip (`_speaker_turn_sticker_windows()`):** Khi đầu lượt nói chạm Chapter Card bên trái nhưng phần còn lại `>= 0.45s`, dời `start = b_en + 0.12` thay vì hủy bỏ cả lượt.
- **Intro gọn nhanh (`2.0–2.3s`) & đồng bộ `16:9`/`9:16` (`0ad7818`):** `kinetic_slam: 2.0s`, `tabloid_stamp: 2.1s`, `magazine_photo: 2.3s`; băm theo `video_title | video_subtitle | content_vibe`.
- **Sạch vùng giữa mặt:** Remap `top-center` → `top-left`/`top-right` cho contextual stickers; tăng `cue_version: 46 → 47`.

---

## 4 Khung Ảnh Mới & Kết Ấm Có Hồn (`VlogStickerOverlay.tsx`, `longform_vlog.py`, `app.py`, `index.html`)

- **4 khung ảnh mới (`photo_cards`, đưa lên đầu vòng xoay `auto`):**
  - `ig_story`: Khung Instagram Story (progress bar, header tên hội, poll 2 nút `CÒN TỈNH` / `XỈU RỒI`).
  - `ticket_pass`: Vé VIP sự kiện (rãnh xé răng cưa + mã vạch + tiêu đề).
  - `magazine_quote`: Bìa tạp chí hiện đại (thanh dọc màu accent + câu trích dẫn in đậm).
  - `dual_collage`: Ghép đôi 2 ảnh Before/After (`photoSrc2` lấy từ ảnh khác trong `photo_cards`).
- **Tăng "hồn" cho kịch bản:** Nhắc AI lắng 1 nhịp chân thành/ấm áp ở 1–2 câu cuối cùng (`cười → ấm`) và phản ứng nối đuôi tự nhiên với đoạn thoại/tiếng cười thật trong clip gốc.
- **Đồng bộ cache:** `VlogStickerOverlay ui_v: 12 → 13`, `cue_version: 45 → 46`.

---

## Mở Khóa `subtitle_style` & `color_palette` Khi Để `auto`

- **Phụ đề (`longform_vlog.py`):** Khi `preferred_subtitle_style = "auto"`, bỏ khóa cứng `vp_prof["subtitle_style"]`, ưu tiên lựa chọn của AI hoặc xoay trong `valid_sub_styles`.
- **Cặp màu (`longform_vlog.py`):** Thêm `rotate: bool = False` vào `resolve_duo_color_palette()`; khi để `"auto"`, xoay giữa các cặp màu hài hòa hợp năng lượng vibe (không khóa 1 cặp duy nhất).
- **UI & Cache (`index.html`, `app.py`):** Đổi nhãn `"auto"` sang `🎲 Tự động đa dạng (AI chọn, không khóa theo Vibe)`; tăng `cue_version: 44 → 45`.

---

## 3 Kiểu Intro Mới Xoay Random (`VlogIntro.tsx`, `types.ts`, `longform_vlog.py`)

- **`kinetic_slam` (`2.2s`):** Chữ đập từng dòng không hộp rồi tách trượt sang 2 bên.
- **`magazine_photo` (`2.6s`):** Poster tạp chí chữ lớn không nền + 1–2 ảnh thật từ `photo_cards` cắt Polaroid nghiêng góc (tự fallback `kinetic_slam` nếu project chưa có ảnh).
- **`tabloid_stamp` (`2.4s`):** Bản tin nóng dải đỏ `ĐỘC QUYỀN` + ảnh thật + con dấu `BẤT ỔN!` đóng cộp.
- Thu gọn `disclaimerText` thành 1 dòng chữ mờ mảnh dưới đáy. Xoay random theo `time.time_ns()` cho vibe sôi nổi (`VlogIntro ui_v: 3 → 4`, `cue_version: 43 → 44`).

---

## Lột Xác Mặc Định — Cold Open, Music Cut & Xoay Góc Nhìn

- **Music Cut (`longform_vlog.py`):** Thêm `_compute_punchline_bgm_drops()` tự ngắt BGM `0.65s` trước 2–3 cú punchline (`record_scratch`/`vine_boom`/`dramatic_boom` hoặc `surprised`/`dramatic`), gắn thẳng vào `bgm_drop_wins` hiện có; tắt tự động trên vibe trầm (`cinematic_deep`, `retro_nostalgia`, `docu_natgeo`).
- **Cold Open mặc định (`longform_vlog.py`):** Vibe nhanh/hài (`pov_comedy`, `vlog_genz`, `creative_internet`, `couple_debate`, `rpg_quest`, `nonstop`, `turbo`) mặc định bật `_eff_skip_intro` — không còn hộp vàng `VlogIntro` che khung sau hook.
- **Xoay thật `HOOK_FORMULAS` + `POV_ANGLES` (`longform_vlog.py`):** Dùng `time.time_ns()` khi không truyền `seed` để mỗi lần tạo kịch bản mới tự đổi công thức mở bài lẫn góc nhìn kể (*Chủ xị*, *Nạn nhân*, *Người đứng ngoài soi*, *Đạo diễn hiện trường*).
- **Đồng bộ cache:** `cue_version: 42 → 43`.

---

## Hook 4 Công Thức, Open Loop, Biểu Cảm VieNeu-TTS & Intro 2.4s

- **Mở bài nhanh & khác biệt (`longform_vlog.py`):** Rút `intro_dur` `4.5s → 2.4s` cho vibe sôi nổi (`pov_comedy`, `vlog_genz`, `creative_internet`, `couple_debate`, `rpg_quest` hoặc `nonstop`/`turbo`); thêm `HOOK_FORMULAS` + `pick_hook_formula()` (`flash_forward`, `countdown`, `ranking`, `cold_banter`).
- **Kèo giữ chân & đạo diễn sắc hơn (`longform_vlog.py`):** Tiêm Open Loop (đầu → nhắc giữa → chốt cuối kèm câu hỏi mở), cấm tiêu đề/phụ đề khuôn mẫu lặp lại, siết `director_cues` chỉ gắn sticker khi đúng hành động/vật thể rõ.
- **Biểu cảm giọng VieNeu-TTS rõ hơn (`longform_vlog.py`):** Nâng `_VIENEU_EMOTION_PARAMS` cho vibe sôi nổi lên mức vàng (`amused: +4.2%`, `excited: +5.2%`, `surprised: +6.0%`, `sigh: -4.0%`, `dramatic: -2.8%`); vibe trầm giữ êm tự nhiên.
- **Đồng bộ cache:** `cue_version: 41 → 42`.

---

## Khớp Cảnh & Dịch Phụ Đề Tự Nhiên (`longform_vlog.py`, `style_dna.py`)

- **Tăng keyframe mẫu cho AI Vision:** `frames_per_chap` tăng `4 → 6` cho nhịp nhanh (`ratios = [0.06, 0.24, 0.44, 0.64, 0.82, 0.94]`), `3 → 4` cho chương thường, giúp AI thấy rõ các pha chuyển bối cảnh cuối chương (VD: phòng đêm → đường phố/ăn sáng hôm sau).
- **3 chốt chặn kịch bản đối thoại:** Chốt chặn vật thể/đồ ăn (không đoán mò đồ không rõ), khóa cứng tên trong `dialogue_cast` (cấm bịa tên lạ), và bắt buộc xoay câu cuối sang bối cảnh mới khi đổi cảnh.
- **Dịch phụ đề Anh theo nghĩa tự nhiên (`style_dna.py`):** Thêm hướng dẫn dịch thành ngữ/slang Việt theo ngữ cảnh thay vì dịch sát từng chữ.

---

## Phóng To `voice_island`/`discord_ring`, `auto_mix` 4 Kiểu & Dọn Dropdown

- **Phóng to rõ mặt (`VlogSpeakerBadge.tsx`):** `voice_island` (`78 → 160px` 16:9, `70 → 122px` 9:16, `islandH: 62 → 80px`); `discord_ring` (`124 → 176px` 16:9, `110 → 145px` 9:16, `ringSz: 112 → 152px`).
- **Nâng cấp `auto_mix` (`longform_vlog.py`):** Trộn đủ 4 kiểu tôn ảnh nhân vật (bỏ 3 kiểu cũ): lượt thường xoay vòng `voice_island` / `discord_ring` theo nhân vật, câu chốt xoay vòng `cutout_pop_card` / `speaker_pop_moments` (bật ra từ mép!).
- **Dọn dropdown UI (`index.html`):** Gỡ 3 option cũ (`arrow_handdrawn`, `comic_dots`, `peek_edge`), đặt `auto_mix` làm mặc định và tự map config cũ sang `auto_mix`; giữ nguyên fallback backend.
- **Đồng bộ cache:** `VlogSpeakerBadge ui_v: 7 → 8`, `cue_version: 40 → 41` (đã xác nhận xóa sạch `1f389.webp` trong `0f2172b`).

---

## Cắt Đoạn Trực Quan Trong Clip Thô (`skip_ranges`)

- **Backend (`source_audio.py`, `app.py`, `longform_vlog.py`):** Thêm `skip_ranges` (song song `ranges` tắt tiếng) trong `clip_audio_rules.json` + `ClipRuleRequest`; thêm `merge_ranges()`, cập nhật `filter_intel()` bỏ lời thoại Whisper chạm `skip_ranges`; thêm `_subtract_skip_ranges()` cắt sạch đoạn đỏ ở cả 2 nhánh của `build_longform_timeline_plan()` (bỏ mảnh `< 1.2s`).
- **UI trực quan (`index.html`):** Thêm `#preview-trim-panel` ngay dưới `<video>` trong `#media-preview-modal` gồm thanh vạch màu tương tác (đỏ = bỏ hình+tiếng, vàng = chỉ tắt tiếng), 2 nút 1 chạm `[ Đặt đầu` / `Đặt cuối ]`, chip bấm tua/xóa, và checkbox `Tự nhảy qua đoạn bỏ`.
- **Kiểm thử:** `py_compile`, `node --check`, `24/24` tests OK, `playwright-cli` `0 console errors`.

---

## Chống Chồng Lấn Overlay (`longform_vlog.py`, `app.py`)

- **Luật 1 cue = tối đa 1 hiệu ứng đạo diễn:** Khi `dir_lottie` được đặt, bỏ qua `dir_pop` ở cùng giây (`_placed_this_cue`); ghi toàn bộ vào `_dir_busy` và đưa vào `_special_blocked` cùng `card_blocked` và `speaker_busy` để `creative_fx` & `photo_card` không chồng giờ/góc.
- **`photo_card` tự né nhân vật đang nói:** Nếu bên góc ảnh (`top-left`/`top-right`) trùng lượt nói ở `speaker_windows` trong khi góc đối diện trống, tự lật sang góc đối diện.
- **Đồng bộ cache:** Cập nhật `dir_lottie`/`dir_pop` lên `ui_v: 12` và tăng `cue_version: 38 → 39`.

---

## 4 Hiệu Ứng Nhân Vật Mới (`voice_island`, `discord_ring`, `cutout_pop_card`, `auto_mix`)

- **Component (`VlogSpeakerBadge.tsx`, `types.ts`):** Thêm 3 bố cục mới tái sử dụng 100% `renderSpeakerVisual(size)` với `overflow: visible` (tương thích sticker động custom `.webm`, Lottie `.json`, `.png` kèm hiệu ứng).
  - `voice_island`: Dynamic Island viên thuốc sóng âm 5 thanh gọn nhẹ, sticker nhô nhẹ bên mép.
  - `discord_ring`: Vòng tròn phát sáng xung nhịp đặt sau sticker — cực rõ cho cảnh 3–4 người.
  - `cutout_pop_card`: Thẻ nhân vật viền trắng cắt tay + nền tia sáng chéo + tag cảm xúc ngắn (`GẮT!`, `CÀ KHỊA!`, `ỐP LA!`).
- **Backend & UI (`longform_vlog.py`, `app.py`, `index.html`):** Mở rộng `SPEAKER_BADGE_STYLES` + `TURN_BASED_SPEAKER_BADGE_STYLES` cho A/B/C/D; thêm `auto_mix` (lượt thường chạy `voice_island`, câu chốt bật `cutout_pop_card`). Tăng `VlogSpeakerBadge ui_v: 6 → 7`, `cue_version: 37 → 38`.
- **Kiểm thử:** `py_compile`, `npx tsc --noEmit`, `node --check`, `32/32` tests OK.

---

## Photo Card Aspect/Auto, Face-Safe Stickers, Opening Badge & Nonstop Coverage

- **Photo Card theo tỉ lệ ảnh gốc (`types.ts`, `VlogStickerOverlay.tsx`, `app.py`, `longform_vlog.py`):** Lưu `aspect` (Pillow + `exif_transpose`) khi upload/import/normalize, truyền `photoAspect` sang Remotion; tự bóp `cardW` và khóa trần `imgH` cho ảnh dọc (`objectPosition: 'center 25%'`) để không cắt đầu hay đè phụ đề (`VlogStickerOverlay ui_v: 12`).
- **Chế độ `frame_style: "auto"` (mặc định cho ảnh mới thêm):** Dropdown `🎲 Tự động (AI chọn kiểu)` ở `index.html`, dùng chung `resolve_photo_card_frame()` (theo hướng ảnh, vibe, chống lặp liên tiếp, seed deterministic) cho cả bước gắn `PHOTO_CARD_SFX` và bước render Remotion để âm thanh luôn khớp khung. Thêm `whitespace-nowrap` cho nút `Xem`/`+ Thêm` trong lưới chọn ảnh.
- **Chống sticker/mũi tên che mặt (`longform_vlog.py`):** Ép `center-*`/`mid-*` → `top-left`/`top-right` cho contextual stickers; đổi mặc định `showArrow` thành `False` (chỉ bật khi `variant == "pointer"` ngoài vùng mặt trung tâm `30..70% × 18..65%`); cho `dir_lottie` né thêm `speaker_busy`.
- **Mở lại badge nhân vật đầu clip (`longform_vlog.py`):** Giữ nguyên `card_blocked` cho sticker/FX; truyền `speaker_card_blocked` riêng (`side_blocked`) vào `_speaker_turn_sticker_windows()` để Chapter Card bên trái không chặn nhân vật bên phải và giảm trống nhân vật đầu video.
- **Tăng độ phủ thoại `nonstop` (`longform_vlog.py`):** `blocks_per_chap: 12 → 14`, `word_multiplier: 3.45 → 4.0` (`PACING_PRESET_OVERRIDES["nonstop"]`).
- **Kiểm thử:** `py_compile`, `node --check`, `npx tsc --noEmit`, `31/31` tests OK (`test_pipeline_smoke.py` + `test_vibe3_upgrade.py`); đã tăng `cue_version: 36 → 37` và thêm `_fill_photo_card_aspects()` backfill tỉ lệ cho ảnh cũ (khớp SFX/Remotion). `playwright-cli`: `0 console errors`, `hasAutoOpt: true`, `hasNowrapBtn: true` (ghi nhận `scrollW: 460` ở trang ngoài tại `390/320px` — ngoài phạm vi sửa).

---

## Vibe 3.0 · Asset Registry (16 Vibe), Storytelling Arc, Beat Timing & Instant Tab 8

- **110 Lottie JSON đã xác minh (`longform_vlog.py`, `lottieStickerManifest.ts`):** Phân 6 nhóm ngữ cảnh (`comedy_meme`, `party_social`, `food_taste`, `travel_nature`, `mystery_drama`, `warm_emotion`) — Bước 2 lọc gửi ~52 mã hợp đúng vibe (bỏ hoàn toàn pháo giấy `1f389`).
- **46 BGM & 21/21 SFX thật theo vibe (`VIBE_BGM_POOLS`, `VIBE_SFX_PROFILES`, `PHOTO_CARD_SFX`):** Nối đủ `record_scratch`, `cricket`, `vine_boom`, `boing`, `suspense_sting`, `heartbeat_low`, `clock_tick`, `dramatic_boom`, `camera_shutter`, `snap_finger`, `notification`, `sparkle_chime`... Vibe trầm (`cinematic_deep`, `retro_nostalgia`, `docu_natgeo`) chỉ dùng SFX nhẹ `gain <= 0.18`.
- **Storytelling Arc 16 vibe & thoại Ping-Pong:** Tiêm đúng 1 Arc (~1 dòng gọn) theo vibe đang chạy, xen kẽ câu dẫn `12–16` từ với câu chốt `2–5` từ, chống văn mẫu AI, hỗ trợ `sfx_mood` tùy chọn.
- **`beat_timing` & 3 motion sticker mới (`VlogStickerOverlay.tsx`, `longform_vlog.py`):** Căn sticker lệch về nhịp câu chốt (`compute_director_beat_time()`), thu gọn nhẹ `free_pop` (`0.26`), thêm `drop_bounce`, `orbit_peek`, `double_combo` (`ui_v: 11`, `cue_version: 36`).
- **Tab 8 mở tức thì & `time_matched_photo` (`app.py`, `longform_vlog.py`):** Nâng trần ảnh `60 → 300`, chỉ đọc cache `.HEIC` sẵn có khi tải danh sách (convert lazy ở `/image-thumb`). Ghép ảnh `auto` theo giờ chụp EXIF khi nằm trong `±30 phút` của clip thô, còn lại fallback chia đều theo chương (`resolve_photo_card_time()`).
- **Kiểm thử mới:** `scripts/test_vibe3_upgrade.py` (6 tests) — chạy chung toàn bộ `44/44 OK`.

---

## Bold Photo Cards, Ending Ken Burns, Tab 1 Media Filter & Nonstop Coverage Fix

- **Tăng độ phủ & tốc độ `nonstop` (`longform_vlog.py`):** `blocks_per_chap: 10 → 12`, `word_multiplier: 3.05 → 3.45` (kéo `timeline_pct` lên `~82–85%`); `target_wps: 5.0 → 5.25` (`min_wps: 4.85`, `max_wps: 5.8`, `max_factor: 1.26`).
- **Chặn 2 lỗi đè hình bằng tọa độ thuần (`longform_vlog.py`):** Truyền `card_blocked` vào `_speaker_turn_sticker_windows()` để né `Chapter Card`/`Outro`; neo `dir_lottie` về `top-left`/`top-right` tránh rơi giữa mặt.
- **3 khung ảnh mới & Ending phim chiếu rạp (`types.ts`, `VlogStickerOverlay.tsx`, `VlogOutro.tsx`):** Thêm `tabloid_cover` (`TIN NÓNG`), `character_card` (`SSR` + thanh `Tỉnh táo`/`Độ lầy`), `wanted_card` (`TRUY NÃ` vui); thêm `use_as_ending` làm nền `VlogOutro` zoom chậm *Ken Burns* kèm dòng `Diễn viên chính: ...` từ `dialogue_cast`.
- **AI tự chú thích & lưu bền vững (`app.py`, `longform_vlog.py`):** Ảnh `photo_cards` để trống chú thích tự gắn chữ ngắn 2–5 từ hợp chương (`caption_source: "ai"`), không bao giờ ghi đè chữ tự gõ (`"manual"`).
- **Tab 1 duyệt chung Video + Ảnh + EXIF + Filter (`app.py`, `index.html`):** Giữ chung `02_video_tho/` qua SMB, trả `raw_images` kèm `W×H`/`KB-MB`/`EXT`/giờ chụp EXIF, thêm bộ lọc **`Tất cả / 🎬 Video / 📸 Ảnh`** và nút 1 chạm `⭐ Đưa vào video`.

---

## Photo Cards, Editorial Chapter Line, Vibe Cuts & Faster Comedy Tempo

- **Ảnh kỷ niệm thủ công theo project (`photo_polaroid`, `app.py`, `index.html`, `longform_vlog.py`, `VlogStickerOverlay.tsx`):**
  - Upload hoặc chọn ảnh sẵn có từ `02_video_tho/` / `05_output/best_photos/` lưu vào `04_workspace/photo_cards/` (tối ưu JPEG ≤1400px, fallback FFmpeg cho `.heic`).
  - Cấu hình `photo_cards` lưu bền vững trong `longform_config.json` (bật/tắt, đổi thứ tự, chú thích ngắn, `auto`/`chapter`/`at_sec`, 3 kiểu khung `polaroid`/`pip`/`film`). Không đưa vào `str_fields`; băm vào `ov_hash` (`cue_version: 34`, `VlogStickerOverlay ui_v: 9`).
- **Chapter Card tối giản (`editorial_minimal_line`):** Thêm vào `VlogTitleStyle`, `VlogChapterCard.tsx` (kicker vàng + vạch kẻ mảnh + tiêu đề trắng đậm không đóng hộp), fallback thoáng trên `VlogIntro.tsx` (`ui_v: 3`).
- **Tách cắt cảnh theo từng vibe (`app.py`, `longform_vlog.py`):** Đưa `content_vibe` vào `timeline_signature` để chặn tái sử dụng nhầm `_lf_step1_plan.json` giữa các vibe khác nhau, và tạo seed `jitter` xác định theo vibe trong `build_longform_timeline_plan()`.
- **Tăng tốc giọng & lọc caption (`longform_vlog.py`, `app.py`):** Nâng `_normalize_sentence_tempo_pcm()` riêng cho `nonstop` / `pov_comedy` / `vlog_genz` lên `target_wps: 5.0` (`min_wps: 4.6`, `max_wps: 5.6`, `max_factor: 1.22`); vibe chậm giữ `4.4`. Lọc `strip_vieneu_emotion_tags()` cho `social_description` cả đường AI lẫn fallback.

---

## Colorful FX 2.0 & Cleaner Speaker Subtitles

- **Speaker Badge (`VlogSpeakerBadge.tsx`, `longform_vlog.py`):** Phóng `speaker_turn` lên **`0.19` (16:9) / `0.18` (9:16)**, thu gọn mũi tên `size * 0.24`, thêm sóng âm gradient 3 thanh (`~18px`) sát tên, tăng `ui_v: 5`.
- **Phụ đề ASS gọn sạch (`longform_vlog.py`):** Bỏ tiền tố `{label} ` lặp lại ở đầu dòng khi `compact_speaker_tags` bật **và** `has_matching_turn` đúng (badge động đã hiện tên trên màn hình); giữ màu phụ đề riêng theo người nói và vẫn giữ tên đầu câu nếu tắt badge.
- **Đa sắc FX cũ & 3 variant mới (`VlogStickerOverlay.tsx`, `types.ts`, `longform_vlog.py`):** Làm mới màu cho `chat_bubble_duo` (iMessage xanh dương `#0EA5E9` + xanh ngọc/cam), `mood_meter` (`#22D3EE → #FACC15 → #F43F5E`), `time_stamp` (tím→cyan), `raw_quote_pop` (xoay vàng/hồng neon/cyan). Thêm `comic_burst`, `vs_scoreboard`, `sticker_badge_pop` dưới trần chung **6–8 Special FX / ~2 phút**, giãn cách tối thiểu **≥10s** (`ui_v: 8`, `cue_version: 33`). Không thêm filter, overlay phủ khung, pháo giấy hay zoom video thô.
- **Mũi tên trỏ vật thể an toàn (`longform_vlog.py`):** Nhắc AI điền `target_x`/`target_y` và `show_arrow: true` chỉ khi nhìn rõ vật thể trên ảnh; giữ khóa `show_arrow: false` nếu không chắc vị trí.

---

## Creative FX Pack & Nonstop 2.0

- **Thoại `nonstop` 80–85% + Micro-overlap (`longform_vlog.py`):** Nâng `blocks_per_chap: 10`, `word_multiplier: 3.05` (`12–20 từ/lượt`). Cho phép câu phản ứng cực ngắn (`1–3` từ) của người nói khác slot bắt sớm `0.15s` (tắt ở cảnh trang nghiêm).
- **SFX đồng bộ đúng nhịp:** Tự gài SFX nhẹ (`pop`/`ding`/`swoosh_soft`, `gain: 0.26`) khớp lúc chữ bay Kinetic bật ra (tránh trùng `±1.2s`, tôn trọng `sfx_level="off"`).
- **3 hiệu ứng sáng tạo mới (`VlogStickerOverlay.tsx`, `types.ts`, `longform_vlog.py`):** `chat_bubble_duo` (cụm 2 bong bóng chat từ cặp thoại thật), `mood_meter` (thanh bar 30fps `ĐỘ BẤT ỔN` / `ĐỘ HYPE` / `ĐỘ MẤT HÌNH TƯỢNG`), `time_stamp` (pill `🕒 HH:MM · Tên chặng` trích giờ thật từ tên file). Dùng chung `special_blocked` chống đè nhau & né Intro/Chapter/Outro; `ui_v: 7`, `cue_version: 32`, ghi `creative_fx_count` vào `lf_meta` & `Cấu hình & Copy`.

## Trend Upgrade · Thoại `nonstop`, Lottie 30fps chuẩn cảnh, Kinetic Text & VieNeu Prosody

- **Thoại liên tục `nonstop` (`longform_vlog.py`, `narration_coverage.py`, `index.html`):** Thêm preset tiết tấu độc lập `nonstop` (`sentence_pause_sec: 0.12`, `max_block_gap_sec: 0.20`, `blocks_per_chap: 8`, `word_multiplier: 2.75`, `flexible_target("nonstop") = (78, 92)`) giữ nguyên các preset cũ.
- **Fix dứt điểm giựt sticker & bỏ lấy bừa (`VlogStickerOverlay.tsx`, `longform_vlog.py`):** Tự động dùng `<SharedLottieSticker>` (vector mượt 30fps) khi `reactionSrc` là `assets/animated_stickers/<stem>.webp` hoặc `lottie_stickers/<stem>.json` có sẵn trong `AVAILABLE_LOTTIE_STEMS`, làm dịu `stamp_slam`/`shock`, tăng `ui_v: 6` & `cue_version: 31`. Xóa bỏ fallback xoay vòng lấy bừa trong `_context_cues()`.
- **AI Đạo diễn `director_cues` + Chữ bay Kinetic Trend (`longform_vlog.py`, `VlogStickerOverlay.tsx`, `app.py`):** Đưa đúng 29 mã `CURATED_LOTTIE_STICKERS` đã xác minh trên đĩa vào prompt Bước 2 để AI gắn `sticker_id` và `pop_text` trực tiếp vào `narration_blocks` (0 lượt AI thêm) → Bước 3 map sang **giây thực chính xác** → Bước 4 render tối đa 20 sticker Lottie + 12 chữ bay (`kinetic_slam`, `kinetic_tilt`, `kinetic_float`) đối diện nhau ở 6 vùng an toàn.
- **VieNeu-TTS biến thiên cảm xúc thật & Audit minh bạch:** Nối `emotion`/`delivery` vào `_run_vieneu_infer()` (`temperature` `0.68–0.92`, pitch FFmpeg `-2.0%..+3.0%`). Ghi `voice_engine_counts`, `director_stickers_count`, `director_pops_count` vào `lf_meta` & hiển thị ở `Cấu hình & Copy`.

## Project Config & Voice · Lưu trọn bộ theo project + VieNeu mặc định + Safe Updater

- **Lưu & nạp lại đầy đủ (`app.py`, `index.html`):** `saved_lf_cfg` (ghi `longform_config.json`), `saveProjectCastConfigNow()` (tự lưu debounce 450ms khi đổi bất kỳ control nào trong `_AUTO_SAVE_PROJECT_IDS`) và `syncLongformProjectsUi()` giờ đồng bộ trọn bộ: vibe, pacing, cut_pace, tỷ lệ khung, bảng màu, title/subtitle/song ngữ, SFX, chuyển cảnh, sticker/kiểu đồ họa/phản ứng, BGM/volume, zoom động, giữ màu gốc, chồng câu AI, tắt giọng/ẩn phụ đề, nhãn cảnh báo, `overview_hook_style`, `raw_speech_pops`, dàn nhân vật A/B/C/D. Project mới chưa có key riêng sẽ kế thừa mặc định chung.
- **VieNeu-TTS mặc định toàn kho (`longform_vlog.py`, `app.py`, `index.html`):** Đổi `expressive_voice_mode` mặc định sang `"vieneu"`, áp dụng cho cả 11 giọng clone `f5_tts` lẫn 4 giọng `edge_tts` (qua `hybrid_f5_ref`). Bỏ dropdown thừa trên UI (chỉ giữ chip nhỏ). Tự cấm `[cười]` ở vibe/chương trang nghiêm (`cinematic_deep`, `retro_nostalgia`, `docu_natgeo`, đám giỗ/tưởng niệm…) và luôn fallback ngầm sang F5/Edge nếu thiếu `vieneu` hoặc lỗi infer.
- **Safe Updater (`scripts/updater.ps1`):** Tự kiểm tra và cài `vieneu` dạng **non-fatal** khi máy khác bấm Update (đã có thì bỏ qua 0s; lỗi mạng chỉ cảnh báo `[WARN]` và vẫn hoàn tất Update bình thường).

## Voice · Giọng cảm xúc tự nhiên (`VieNeu-TTS v3 Turbo`, `expressive_voice_mode`)

- **Engine opt-in an toàn (`scripts/voice_engine.py`, `scripts/longform_vlog.py`):** Cài `vieneu 3.9.0` (chỉ thêm `vieneu`, `sea-g2p`, `kaldi-native-fbank`, không đụng `torch`/`f5_tts`; đo thực tế trên RTX A500: `~485 MB VRAM`, `48 kHz`, infer `3.77s` cho câu `4.40s`). Tái sử dụng trực tiếp file `.wav` giọng clone hiện có của nhân vật A/B/C/D.
- **Thẻ cảm xúc & chống lộ phụ đề:** Khi bật `expressive_voice_mode = "vieneu"`, Bước 2 hướng dẫn AI chèn tự nhiên `[cười]`, `[thở dài]`, `[hắng giọng]` (và Bước 3 tự gài nhẹ tối đa 1 thẻ mỗi 3 câu cho câu `amused`/`sigh` nếu kịch bản cũ chưa có). `strip_vieneu_emotion_tags()` luôn làm sạch trước khi ghi phụ đề SRT/ASS hoặc khi fallback sang F5-TTS/Edge/Piper. Fail-soft 100% nếu máy khác chưa cài `vieneu` hoặc lỗi infer; tự giải phóng VRAM sau Bước 3.
- **UX & Đồng bộ (`app.py`, `index.html`, MCP):** Thêm 1 dropdown gọn `#wrap-expressive-voice-mode` trong khối Giọng đọc & Dàn nhân vật (mặc định `off`, chỉ hiện ở Clip dài, tự lưu riêng project), đồng bộ `SERIES_CAST_KEYS`, `PIPELINE_DEFAULT_KEYS`, `Cấu hình & Copy` và MCP allowlist/OPTIONS.

## Longform · Chữ bay từ lời nói thật (`raw_speech_pops`)

- **Tọa độ tương đối & lọc 2 tầng (`scripts/longform_vlog.py`):** Lưu `seg["speech_items"]` (`rel_start`, `rel_end`, `text`, `full`) trong `plan["segments"]` để quy đổi `timeline_start + rel_start` chính xác sau khi chèn Overview/co giãn shot. `_is_clean_raw_quote()` chặn từ cấm (`global_banned_words.json`), rác Whisper, lặp từ, dấu câu lỗi và clip mute/`clip_audio_mode="off"`. Khi Bước 2 chạy, gửi tối đa 15 ứng viên sạch trong cùng lượt prompt để AI chọn `raw_quote_picks` (0 lượt AI thêm); nếu không có `ai_picks`, chế độ `auto` yêu cầu điểm biểu cảm nghiêm ngặt (`>= 3.8`, có `!` hoặc cụm cảm thán rõ) nên trên clip ồn `2026_yep_opswat` tự lọc về `0` thay vì hiện câu nghe nhầm.
- **Render Remotion fail-soft (`types.ts`, `VlogStickerOverlay.tsx`):** Thêm `variant: 'raw_quote_pop'` + mở rộng union `position` đủ 6 vùng phía trên/giữa (`top-left`, `top-right`, `top-center`, `mid-left`, `mid-right`, `lower-mid-right`; không dùng `bottom-*` để tránh đè phụ đề ASS). Tăng `ui_v: 5`, tách file `raw_quote_{idx:02d}.webm`, bọc `try/except` từng câu để không làm hỏng render, ghi `raw_speech_pops_candidates` và `raw_speech_pops_rendered` vào metadata output.
- **Vòng đời cấu hình, UI & MCP (`app.py`, `index.html`, `catalog.py`, `managed.py`):** Thêm `raw_speech_pops: Literal["off", "auto", "rich"] = "auto"` xuyên suốt `OneClickPipelineReq`, `_req_for_project()`, `saved_lf_cfg`, `ov_hash` (`cue_version: 30`), `SERIES_STYLE_KEYS`, `PIPELINE_DEFAULT_KEYS`, `Cấu hình & Copy` và MCP allowlist/OPTIONS. UI đặt 1 dropdown gọn `#wrap-raw-speech-pops` (nhãn `Riêng project`, chỉ hiện ở Clip dài, tự lưu qua `scheduleSaveProjectCastConfig()`).

## Vibe 2.0 · Dàn nhân vật A/B/C/D, 8 mẫu tính cách, Quality Gate & MCP log hygiene

- **Giao diện & nhân vật (`e2f0403`, `963ea4f`, `ecc67f8`):** Gom 4 hộp cấu hình nhân vật thành 2 khối sạch theo `DESIGN.md`; đồng nhất thẻ A/B/C/D (dùng chung kho `/api/voices/characters`, modal sticker ảnh thật `#sticker-picker-modal`, sửa lỗi `readDialogueGuests()` lấy nhầm dropdown kho, sửa lặp icon `🎙️ 🎙️`). Thêm `speaker_a_personality` / `speaker_b_personality` (600 ký tự) xuyên suốt UI – Backend – Prompt – MCP (`catalog.py`, `intent.py`), 8 mẫu tính cách hài chọn nhanh (`Adam Viral`, `Bạn thân cà khịa`, `Giám đốc`, `Phóng viên bất ổn`, `Thánh báo`, `Người kể chuyện`, `GenZ`, `Deadpan`) và 6 mẫu `Bối cảnh giao tiếp`.
- **Vibe 2.0 & kịch bản hài:** `get_vibe_editing_profile()` trong `scripts/longform_vlog.py` giờ scale tương đối cả `shot_sec`, `sentence_pause_sec` và `max_block_gap_sec` theo từng vibe (không bị `Turbo` san phẳng mọi vibe về cùng 1 nhịp). Prompt đối thoại bổ sung chỉ dẫn `setup → punchline → callback` đầu–cuối, cấm tường thuật khô/lặp `tưởng... ai ngờ...`, và cho phép câu phản ứng ngắn có ngữ cảnh (1–3 từ).
- **Quality Gate (`quality_gate`):** `_build_longform_quality_gate()` trong `scripts/webapp/app.py` lưu đối chiếu `Requested vs Effective vs Actual` (vibe, audio mode, `speaker_counts`, lượt đặt/rơi, độ phủ AI, SFX thực trộn, số sticker, `warnings[]`) vào metadata output và hiển thị dòng tóm tắt gọn trên thẻ Kho Video.
- **Cách ly audit log test MCP:** `chatgpt_bridge.py` tôn trọng `OPENREEL_MCP_AUDIT_LOG`, và `scripts/test_mcp_v2.py` ghi audit vào thư mục tạm thay vì làm phình `logs/mcp_audit.jsonl` thật.
- **Còn cần kiểm chứng thực tế:** Render thử 1–2 bản YEP thật (`POV Hài` 3 nhân vật với mẫu tính cách mới) để nghe/đánh giá bằng tai trước khi cân nhắc làm tiếp `AI–AI overlap` hay chuyển cảnh nâng cao (`J-cut / L-cut`, `punch zoom`).

## Longform · Nhịp cắt theo vibe và lời thoại POV Hài

- Khi nhịp cắt hình chọn Liên kết, preset tiết tấu điều chỉnh tương đối dựa trên độ dài cảnh của vibe. Nhịp cắt hình chọn riêng vẫn có ưu tiên. Ngân sách lời bình và phối âm Flexible V3 dùng logic hiện tại.
- Tác vụ tiếp tục có thể dùng timeline đã lưu theo nhịp cắt cũ nếu chữ ký nguyên liệu và cấu hình khớp. Lựa chọn góc thay thế có chỉ dẫn riêng cho POV Hài, GenZ, Trend và Recap.
- Prompt POV Hài ưu tiên tương tác và phản ứng có căn cứ. Mô tả nhân vật gửi tối đa 600 ký tự, bản nháp nhận tên A/B và lượt viết nhận mức SFX. Lời nhắc sticker tùy theo tình huống.
- Giọng Mẫu có kho nhân vật dùng lại. Vlog dài ở chế độ Đối thoại nhận thêm khách mời C/D, lưu bản sao trong yêu cầu tác vụ và kịch bản. Giữ nhãn theo người nói trong phụ đề và hỗ trợ sticker khách mời ở chế độ Bật mép đúng câu.
- MCP nhận khách mời qua production options và lượt thoại C/D trong Director Plan. Bước kiểm tra đối chiếu người nói, cấu hình và giọng đã cài.
- Đạo diễn có thể so thêm khoảnh khắc C khi còn đủ đoạn nguồn an toàn. Có mức SFX tự động theo vibe và số ứng viên hiệu ứng trong thông tin phối âm. Cần xuất video mới để đánh giá chất lượng sáng tạo và đo hiệu năng F5 nhiều giọng.

## Longform · Lưu chế độ âm gốc và hàng đợi

- Lưu cả clip_audio_mode và keep_clip_audio trong mặc định và longform_config.json. Khi tạo mới, ưu tiên lựa chọn trực tiếp, cấu hình Project rồi mặc định chung. Cờ cũ false giữ tắt âm, true chưa xác định chế độ. Lưu mặc định clip ngắn giữ nguyên cặp cấu hình âm thanh Vlog.
- Tác vụ trực tiếp, hàng đợi nhiều vibe, Series và MCP chuyển tiếp chế độ riêng từng Project. Thẻ chờ và bản xuất có nhãn âm gốc. Khi tạo bản xuất mới lưu requested_clip_audio_mode và flexible_audio_version để đối chiếu. Không sửa ngược snapshot hay hàng đợi cũ.
- Server Windows chạy qua uvicorn ghi UTF-8 khi chuyển log ra tệp. Khôi phục bước 2 có kiểm tra cho cả lỗi line và lỗi mã hóa tại dòng Edge TTS thử lại. Kiểm tra Chrome mô phỏng 320/390/1440px và 162 bài kiểm thử, chưa chạy lại video thật.

## Longform · Flexible V3.1

- Overview và trailer dùng câu 1 của chương 0 và 999. Bộ xếp lời V3 ưu tiên dành chỗ cho mốc hình nếu không mất lượt thoại và giảm được xung đột. MCP preflight dùng cùng tùy chọn. Kịch bản đã lọc được đếm lại theo các câu thực sự đã kiểm tra.
- Turbo V3 dùng độ phủ toàn clip khi chọn khoảng bổ sung và so sánh bản thử. Giữ tối đa một vòng bổ sung, không tăng tốc giọng để ép đạt ngưỡng. Tốc độ đọc gần nhất của tổ hợp giọng và nhịp trong project lưu ở 04_workspace/_lf_voice_rate.json, dự toán mặc định 4,6 từ/giây khi chưa có mẫu.
- Khi thử lại đúng tác vụ, kiểm tra step2_key trong checkpoint timeline theo job, nội dung, timeline và cấu hình để phục hồi kịch bản độc lập với WAV. Với lỗi 'line' trước bản sửa, nút Thử lại cấu hình cũ kiểm tra thêm thời điểm tạo tệp và lời hiển thị. Không dùng checkpoint âm thanh V2 cho timeline V3.
- 147 kiểm thử đạt. YEP 126,94s, giọng mô phỏng 4,6 và 5,3 từ/giây đều đặt 26/26 lượt, 71,1% và 61,7%. Ba câu thử nâng trường hợp nhanh lên 68,8%. Cần nghe bản thật để đánh giá phối âm, mốc hình và chất lượng nội dung.

## Longform · Flexible V3

- Tác vụ Flexible mới cho AI dẫn xuyên hội thoại. Giữ transcript hợp lệ làm ngữ cảnh và hạ tiếng hiện trường theo giọng AI. Clip raw_full ưu tiên toàn đoạn, auto_duck riêng bảo vệ vùng thoại, lower giữ mức 30%, off bỏ tiếng. Giữ các quy tắc quyền riêng tư và phạm vi tắt âm.
- Viết, xếp giọng, bổ sung và MCP preflight dùng chung original_speech_windows. Mốc mềm theo toàn clip (target_basis=timeline) lần lượt 20–35%, 35–50%, 50–65%, 65–80% cho Chill, Balanced, Fast, Turbo. Tác vụ tiếp từ checkpoint V1/V2 khớp chữ ký dùng lại timeline phiên bản cũ.
- Mô phỏng trên snapshot YEP 1797861612 với 45 lượt giả lập dài 3,5 giây xếp được 88,86 giây trong đoạn 76,2–190,75 giây. Cần đánh giá nội dung và độ rõ bằng bản dựng mới. 115 test đạt. Kiểm tra riêng lựa chọn và nhãn báo cáo ở 320/390/1440px bằng Chromium.

## Tách Ảnh Đẹp · Dọn album và cải thiện lời dẫn Dồn dập

- Đưa Xóa tất cả ra cạnh Tuyển lại album. Có thể chọn từng ảnh, chọn theo bộ lọc (kể cả bộ lọc cùng clip) và dọn album giữ ảnh đã thích. API dùng khóa album hiện có, kiểm tra project và từ chối dọn khi tác vụ ảnh đang chạy.
- Turbo + Auto-Duck lưu thêm nhận diện tiếng ngắn, nhỏ tương đối và không có transcript gần đó. Các thiết lập giữ âm gốc 100% của clip vẫn áp dụng. Cache cũ bổ sung dấu hiệu bằng phân tích âm thanh local, không yêu cầu chạy lại Whisper.
- Ưu tiên mốc hình phù hợp khi xếp lời, bổ sung cảnh báo khi lời toàn video dưới 35% và B-roll có đủ chỗ. Mốc 35% là tín hiệu kiểm tra, giữ chế độ duyệt của tác vụ. Kịch bản hài được nhắc nối chi tiết đầu–cuối và tách riêng câu chốt.
- Việc chọn bản clip đã cắt tiếp tục theo quyền đã lưu cho từng file. Chưa xác nhận mật độ mới bằng bản xuất thực tế của YEP.

## Longform · Kiểm tra nguồn khi hậu kỳ và báo cáo lời dẫn

- Bản dựng đã lưu kiểm tra clip theo project sở hữu cảnh. Trailer bị chặn nếu nguồn bên tập sau đã mất, đổi quyền hoặc trùng dữ liệu với clip đã loại. Giữ giới hạn hiện tại với bản đã mã hóa lại.
- Trước render, thống kê lời đã đặt báo trường hợp không có lời dẫn, chương có B-roll bỏ trống và khoảng dài bị chiếm bởi tiếng gốc. Tự động vẫn theo chính sách duyệt đã chọn. MCP đọc thêm báo cáo chất lượng, số câu từng giọng và số SFX đã phối.
- Nhật ký so với khoảng mục tiêu ±10% và đánh dấu lệch trên 20%, giữ mốc mềm. Thử xếp hạng cảnh theo số từ nhận diện làm giảm chỗ lồng tiếng của YEP, nên giữ cơ chế chọn cảnh hiện tại.
- Câu chốt hài dùng biểu cảm tập trung cuối lượt nói. Sticker giàu có thêm cơ hội dùng asset được đánh dấu và khớp ngữ cảnh. Phối âm đo mức nhạc nền sau Auto-Duck theo chương. Tuyển ảnh từng clip bỏ thêm ảnh gần trùng với ảnh đã ẩn, khoảng so sánh tối đa 8 giây.
- Chưa có bằng chứng nghe bản dựng mới của YEP để xác nhận khoảng thiếu lời 83 giây đã hết. Các đoạn có tín hiệu giọng nói mà không đủ bằng chứng phân biệt nội dung và tiếng nền vẫn được bảo vệ.

## Longform · Dành chỗ lời dẫn và phối lại checkpoint

- Turbo + Auto-Duck ở chế độ sát mốc có thể bỏ nguyên trích đoạn rời từ clip dài xuất hiện nhiều lần, giữ ít nhất ba lần xuất hiện của nguồn nếu chọn cắt thoại. Giữ nguyên đoạn dính sát nhau và quy tắc cắt người dùng. Giữ khoảng dành cho B-roll khi thời lượng cho phép, ưu tiên giữ nguyên các câu gốc còn trong timeline.
- Checkpoint mới lưu WAV giọng sạch cùng lịch hiệu ứng. Khi chỉ đổi SFX và toàn bộ đầu vào giọng, lời, timeline, căn hình cùng nhận dạng tệp sạch còn khớp, app phối lại từ giọng sạch. Tác vụ cũ tiếp tục theo đường dự phòng.
- Sticker người nói kiểu khoảnh khắc có thể hiện ở câu phản ứng hoặc câu chốt đã có mốc khi không có lượt đối đáp gần. Nhạc do AI phối nhiều chương cân bằng mức tương đối từng bản trong giới hạn khoảng 3 dB, dùng nguyên mức âm lượng người dùng ở bước phối cuối.
- Hàng đợi tách ảnh dừng giữa hai clip đối với chế độ xử lý từng clip. Album tổng hoàn thành lượt hiện tại. Tuyển ảnh đẹp từng clip tránh khung quá gần ảnh đã ẩn. Chê có ghi chú vẫn cập nhật Sổ tay Gu Ảnh.
- Longform và trailer bỏ qua bản sao xác nhận giống hệt dữ liệu của clip đã loại hoặc chuyển vào thùng rác dù tên và đuôi khác. Cơ chế này chưa nhận diện bản đã mã hóa lại. Không tự thay đổi video hoặc cấu hình hiện có.

## Longform sau kiểm tra bản YEP và phục hồi tác vụ ảnh

- Tạo lại giọng từ bản nháp và Hậu kỳ giữ mức SFX đã lưu. Checkpoint cũ thiếu mức SFX chỉ dùng lại bản phối khi chọn mức mặc định Nhẹ. Khi chọn Tắt hoặc Cân bằng, dựng lại phần giọng nếu nguồn checkpoint cũ không xác nhận được mức phối.
- Hàng đợi ảnh yêu cầu project, danh sách clip và tiến độ hợp lệ khi phục hồi. Giữ thứ tự, trạng thái tạm dừng và nguồn tác vụ MCP. Dữ liệu lỗi được lưu bản sao như trước.
- Longform Turbo + Auto-Duck dùng thêm các khoảng đã nhận diện nhạc hoặc tiếng xa. Lời kèm tín hiệu giọng tiền cảnh hoặc dữ liệu chưa rõ vẫn được bảo vệ. Chế độ sát mốc ưu tiên dành chỗ cho B-roll theo ngưỡng mềm. Cấu hình này có phiên bản mới trong dấu kiểm tra timeline.
- Nhật ký có số câu và thời lượng theo người nói, kèm khoảng thiếu lời dẫn dài và thời gian bảo vệ tiếng gốc. Vibe hài ở mức SFX Cân bằng dùng dấu phản ứng/đối đáp để đặt hiệu ứng nhẹ khi chương chưa có hiệu ứng thoại. Khi hai ảnh đồng điểm, ưu tiên ảnh có chất lượng kỹ thuật cao hơn.
- Cache YEP hiện nhận diện phần lớn khoảng nghe được là giọng nói, nên thay đổi dựa trên nhạc/tiếng xa chưa chứng minh đã xử lý hết đoạn lặng 83 giây. Cần kiểm chứng với bản nháp độc lập và kiểm tra mức độ quan trọng của tiếng bàn tiệc.

## Sửa Overview, đo nhạc nền và phục hồi hàng đợi ảnh

- Overview thường và Flash Cut gửi sự kiện SFX cùng định dạng với các phần khác. Bảo vệ lời gốc và lời AI. Hiệu ứng giữa các nhát cắt mở đầu có khoảng cách riêng.
- Nhật ký Longform và snapshot audio_mix ghi RMS của nhạc nền sau chỉnh mức, fade và Auto-Duck, trước khi ghép vào tổng. Cảnh báo mức rất nhỏ để nghe kiểm tra. Đây là mức tín hiệu, chưa đo nhạc bị lấn trong cảm nhận khi nghe.
- Kịch bản tự rà câu dài dòng trong lượt viết hiện có. Câu hỏi thông thường ít bị đọc thành ngạc nhiên. Tuyển ảnh tính thêm mất chi tiết vùng mặt và ưu tiên biểu cảm tự nhiên khi các ảnh gần tương đương. Chất lượng sáng tạo và phối hợp sticker với hiệu ứng còn cần kiểm tra trên project thật.
- Khi hàng đợi ảnh có mục hỏng, lưu bản gốc và tiếp tục với các mục hợp lệ, giữ tạm dừng, tiến độ từng clip và nguồn yêu cầu. Xác minh trộn WAV có Overview và render video mẫu ngang/dọc có và không có giọng.

## Sửa lỗi sau đánh giá Astra

- Chế độ sát mốc ưu tiên loại cảnh có cảnh lân cận gần để giữ các phần đầu, giữa và cuối. SFX Longform hiện trong bộ cài đặt và giữ lựa chọn của người dùng. Resume có thể dùng bản giọng đã phối từ checkpoint cũ nếu các dấu kiểm tra còn khớp.
- Giọng dùng biểu cảm theo câu và khoảng nghỉ theo dấu câu. Log BGM lấy mẫu đỉnh và RMS trước phối trên các định dạng thư viện âm thanh đọc được.
- Tách ảnh trực tiếp, hàng đợi ảnh, render và phân tích MCP dùng chung quyền tài nguyên. Các tác vụ ảnh theo từng clip nhường máy cho render sau clip đang xử lý. Có thêm chế độ tìm ảnh cao điểm hơn và giữ ảnh cũ ở Dự phòng, bỏ tác vụ đang chờ, thử lại phần lỗi và lưu báo cáo qua restart. Chế độ album tổng tiếp tục hoàn thành trọn lượt tuyển.
- Kiểm tra chất lượng sáng tạo thực tế bằng bản nháp trước khi dùng đánh giá video thật. Thử nghiệm tính năng hiện tại dùng dữ liệu mẫu và giao diện PC/iPhone giả lập.

## Longform · Thời lượng và phối âm

- Tác vụ mới có Sát thời lượng, Linh hoạt sáng tạo và Theo tổng clip thô. Chế độ sát dùng mốc mềm cho cả video và trừ dự kiến overview, trailer series, clip mở/kết. App bỏ cả cảnh dư trước lúc viết lời, ưu tiên giữ lời gốc, đầu/cuối và lựa chọn clip chủ động. Giữ timeline khi khóa kịch bản hoặc Director Plan. Clip chuyển chương chèn riêng vẫn có thể làm dài bản xuất. Cấu hình và hàng đợi đã lưu tương thích.
- Longform dùng đúng sfx_level và lưu trong dấu kiểm tra giọng. Hiệu ứng có khoảng cách, tránh lời gốc và lời AI, cắt đuôi nếu hết khoảng trống. Bỏ SFX giữa chương theo chu kỳ. Giữ engine TTS và mẫu giọng hiện hành. Nhật ký báo lệch mốc, lượt chưa đặt, độ phủ B-roll, khoảng lặng và kiểm tra tín hiệu mẫu với BGM WAV.
- MCP có close_duration, sfx_level và mốc thực tế trong phần đánh giá bản xuất. Công cụ và quyền cũ giữ nguyên.

## Tách Ảnh Đẹp · Tuyển theo clip và hàng đợi nhiều Project

- Mặc định Đẹp nhất từng video. Mỗi clip đạt chuẩn có một ảnh chính và có thể có một ảnh dự phòng khác khoảnh khắc. Danh sách clip chưa đạt đi kèm lý do. Các mốc album 5, 12, 25 dùng khi chọn tổng số ảnh hoặc tuyển lại. Giữ quy trình HDR và màu ảnh. Khi cộng dồn, chế độ từng clip giữ ảnh chính đã có.
- Hàng đợi ảnh riêng tại 04_workspace/photo_queue.json. Chụp danh sách clip và cấu hình lúc thêm, thực hiện tuần tự khi render và phân tích MCP nhường tài nguyên. Dừng sau Project, tiếp tục và khôi phục qua lần mở app sau. Chế độ mặc định cộng dồn lưu tiến độ từng clip. Chế độ album tổng làm lại Project dở.
- MCP extract_best_photos nhận count_mode và persistent_queue. get_queue hiển thị hàng đợi ảnh theo quyền đã cấp. Việc dừng hoặc thu hồi quyền MCP giữ các yêu cầu MCP đang chờ ở trạng thái chờ cấp quyền. Kiểm tra lại local_only khi bắt đầu xử lý ảnh AI.
- Xác minh với video thử, thư mục tạm và kích thước desktop/iPhone mô phỏng. Chất lượng giọng và phối âm trên video thật cần nghe sau Update.

## Quản lý Project · Duyệt video thô

- Bộ chọn Project nằm phía trên và mở gập được. Danh sách video dùng chiều rộng trang. Thumbnail giữ đủ khung hình và có nhãn Dọc, Ngang hoặc Vuông theo metadata xoay. Lần đầu mở project sẽ bổ sung metadata xoay vào cache. Kích thước dùng để render giữ như trước.
- Trình xem có Trước, Tiếp và chuyển vào thùng rác. Gỡ nguồn và gọi `load()` trước khi chuyển clip hoặc xóa. Chỉ thử lại lỗi `RAW_FILE_IN_USE` trong khoảng một giây. Thành công thì mở clip tiếp theo hoặc lùi một clip nếu đã ở cuối. Giữ bộ lọc và vị trí cuộn. Nếu xóa thất bại, trình xem mở lại clip đang xem.

## MCP · Xử lý tài nguyên trong lúc render

- Import và tạo sticker từ ảnh hoặc một khung hình, cập nhật phản ứng sticker và đánh dấu ảnh chạy được khi render. Các tác vụ sticker MCP dùng chung một lượt xử lý. Sticker Studio và MCP dùng chung giới hạn xử lý nền và đồng bộ khi ghi metadata.
- Tách album, làm nét ảnh, đóng ZIP, nhập ngoài kho sticker và phân tích video dùng lượt xử lý độc quyền hiện có. Tác vụ chờ trả `queued` qua `get_task_status` với request ID ban đầu. Dừng phiên hủy yêu cầu đang chờ. Các quyền, xác thực URL, phê duyệt và mã chống trùng giữ theo cơ chế MCP hiện hành.
- Longform Vlog chụp danh sách sticker và hiệu ứng ở đầu lần chạy, dùng cho cả hai tỷ lệ. Cập nhật kho qua MCP có hiệu lực khi chạy tác vụ mới. Kiểm thử bằng tài nguyên mẫu và render giả lập.

## Vlog · Nhịp dựng và diễn xuất

- Thời lượng tổng là mục tiêu mềm. Cảnh báo nguồn trên 10/20/30 phút hoặc trên 30% tổng nguồn khi clip từ 60 giây và còn clip khác. MCP preview đọc cache theo phiên bản file. Thiếu cache thì không chạy thêm phân tích.
- Nguyên liệu → Xem trước → Chọn cảnh & âm thanh. Tùy chọn `cut` lưu trong quy tắc từng clip. Auto dùng mẫu hình đã có để lọc góc lặp ở nguồn dài giữa nhiều clip, ưu tiên giữ đoạn có lời nhận dạng được. Giữ cách chọn cũ khi tự khớp hoặc chỉ có một clip. Có thể chọn highlights, proportional hoặc 15/30/60 giây riêng cho phần chính. Cảnh mở đầu và trailer tính riêng. Lọc hình có thể bỏ sót thay đổi nhỏ ở góc máy cố định.
- Kịch bản và lời bổ sung có emotion, delivery, visual_highlight. Ưu tiên câu chốt cho SFX hài. Giọng Mẫu cho phép liên kết mẫu F5 cùng người theo sắc thái. Nếu thiếu mẫu dùng giọng chính của người đó. Báo tối đa 5 khoảng vắng lời AI từ 15 giây cùng phần giữ tiếng gốc.
- `listen_before_render` mặc định tắt, dùng chung luồng duyệt lời và checkpoint. Khi bật, nghe trong Nhật ký trước khi tiếp tục. Bản nghe phụ thuộc vào tệp hiện hành của project, từ chối phát nếu mốc kiểm tra thay đổi. MCP giữ nguyên số công cụ, refresh schema khi dùng tùy chọn mới.

## Vlog · Quyền dùng clip và âm thanh

- Xem video thô → Chọn cảnh & âm thanh, hoặc Quản lý Project → Âm thanh đã chọn. Lưu theo định danh file tại `04_workspace/clip_audio_rules.json` của project. Đổi tên trong cùng ổ vẫn giữ lựa chọn. Khi chép sang máy khác, thay file hoặc di chuyển sang project khác cần kiểm tra và đặt lại quyền. Khóa chỉnh sửa khi có tác vụ trong hàng đợi hoặc đang chạy.
- Áp dụng cho Longform Vlog mới. Tắt âm gốc toàn bản ưu tiên cao nhất. Tắt một clip chặn cả lời gốc trong ngữ cảnh AI. Khoảng tắt dùng giây nguồn. Chọn hàng loạt giữ khoảng riêng và trạng thái loại clip. Không sửa file gốc, ảnh, bản xuất và hội thoại đã lưu. Không áp dụng cho pipeline clip ngắn.
- `source_audio.py`, `longform_vlog.py` và `webapp/app.py` dùng chung lựa chọn. Đối chiếu phiên bản với hàng đợi, checkpoint, kịch bản và snapshot. MCP đọc lựa chọn qua timeline, chi tiết clip và preview production. Không bổ sung quyền ghi MCP. Dữ liệu đã chia sẻ trước đây vẫn cần duyệt riêng.
- Nút xóa nguyên liệu ở trình xem, danh sách Nguyên liệu và Quản lý Project dùng thùng rác `_raw_trash/<id>` của project, gồm file và biên nhận. Khôi phục từ Quản lý Project, không tự dọn hoặc ghi đè file trùng. Bản xuất cũ không tự mất khi xóa nguyên liệu.
- Kiểm tra `scripts/test_clip_rules.py`, các bộ test longform, khôi phục hàng đợi và MCP. Giao diện thử bằng Chromium giả lập PC và iPhone. Chưa thử trên Safari thiết bị thật.

## Tách Ảnh Đẹp · Màu tự nhiên và tuyển lại album

- scripts/photo_frames.py dùng ffprobe và FFmpeg zscale + Hable cho HLG/PQ, đưa về sRGB. Dùng lớp HLG trên iPhone Dolby Vision tương thích HLG. Không xử lý metadata Dolby Vision động. Chỉ tăng tốc lấy ít ảnh từ MOV/MP4 khi đọc được đủ PTS, ngược lại đọc theo chỉ số. Không đổi bộ lọc video. Cần FFmpeg có zscale và tonemap.
- scripts/best_photos.py so cụm khung trước khi gửi AI, kiểm tra nhiều khuôn mặt, chống lặp, cache theo tốc độ và phiên bản màu. Không thêm model. Mắt/cười local chỉ là tín hiệu phụ. Nhanh tắt AI. Nút Tuyển lại chỉ phân nhóm JPEG, giữ Thích và Đã ẩn. Không ép đạt số lượng khi có ngưỡng.
- POST /api/best-photos/review chạy nền trên hàng đợi ảnh của từng project. repair kiểm tra lại JPEG cũ bằng OpenCV, lưu _before_hdr trước khi đổi và ghi từng ảnh. undo phục hồi các bản lưu. Bỏ qua ảnh không khớp, đã che, đã sửa, ẩn, thiếu nguồn. Xóa/thay ảnh cũng dọn bản trước sửa màu. Không đổi lúc render hoặc tự sửa album cũ.
- MCP 2.7 giữ số tool và chính sách, thêm focus=event cho extract_best_photos. Chỉ dashboard có lệnh sửa, hoàn tác và tuyển lại. Kiểm thử scripts/test_album_reactions.py, test_mcp21.py. Kiểm tra thực tế iPhone và cân màu cảm nhận trước khi thay đổi thêm.

## MCP 2.7 · Album, sticker phản ứng và SMB

- 61 công cụ khi đủ quyền, 25 lệnh ghi. get_smb_links chỉ trả liên kết LAN khi share khớp. update_photo_selection và update_sticker_metadata dùng phiên, quyền, chống trùng và biên nhận như các tác vụ tài nguyên khác. Kho sticker dùng chung. Cần Refresh trong ChatGPT.
- scripts/best_photos.py dùng cache ứng viên trong RAM, tuyển theo lô 27, lưu trạng thái selection trong manifest. Ảnh cũ mặc định picked. Giữ favorite khi thay album. Dashboard mặc định tuyển 12 ảnh trên toàn bộ video đã chọn, ngưỡng 8. Dự phòng có thể thêm tối đa 6 JPEG. MCP vẫn chỉ thêm ảnh.
- scripts/sticker_studio.py lưu ngữ cảnh theo tệp trong assets/stickers/_reaction. Tự chèn cần bật trên từng sticker và chọn sticker_reactions trong tác vụ. scripts/longform_vlog.py dùng thời gian câu, từ khóa và khoảng tránh. scripts/remotion_renderer.py dùng mốc từ cho ShortStickerTrack. Không áp dụng cho HyperFrames. Không thay thuật toán dựng timeline hay Native CLI.
- Kiểm thử bổ sung trong scripts/test_album_reactions.py và scripts/test_mcp21.py. Cần xem thử trên iPhone thật, thử SMB trên mạng đích và đánh giá gu ảnh, mật độ sticker trên clip mẫu trước khi chỉnh mặc định tiếp.

## MCP 2.6 · Xem trước tài nguyên qua Secure MCP Tunnel

- Khi có quyền assets, get_asset_preview trả ảnh JPEG qua MCP content, metadata gọn trong structuredContent và ảnh cho widget trong _meta.previews. Ảnh sticker trong widget là PNG giữ alpha. Resource tĩnh ui://openreel/asset-preview-v1.html chỉ đọc theo đúng URI. Tăng phiên bản URI khi đổi giao diện để tránh cache cũ.
- get_task_status kèm JPEG lần đầu đọc kết quả sticker trong phiên (tối đa 64 kết quả chờ), include_preview cho phép yêu cầu lại hoặc bỏ qua. Không lưu Base64 vào biên nhận. Widget chỉ gắn với get_asset_preview. preview.legacy_arguments dành cho client còn bắt project_id. Không dùng marker để truy cập dữ liệu project.
- Sau Update, làm mới công cụ trong ChatGPT. get_machine_info.discovery báo manifest_hash, asset_widget và việc server đã nhận tools/list trong phiên. Chỉ báo này không xác nhận client cụ thể đã cập nhật. Không cần Cloudflare.

## MCP 2.5 · Quyền theo máy và kho sticker chung

- Trong Kết nối ChatGPT trên PC, Luôn cho phép lưu always_allow vào machine.json. Mặc định cũ vẫn thủ công. Toàn quyền trong phiên chỉ áp dụng cho một lần Start. Tự kết nối cần auto và không có user_stopped. Dừng chủ động lưu user_stopped đến khi Start thành công. Đóng app để Update vẫn thu hồi phiên nhưng không ghi cờ dừng chủ động.
- Kho sticker chung chỉ cần assets để đọc, thêm control để nhập và cấp link. import_sticker và kind=sticker trong list_assets, get_asset_preview, get_asset_url, import_asset bỏ qua project_id cũ. create_sticker từ project và các tài nguyên riêng vẫn cần project_id, quyền project, ảnh và kiểm tra local_only. Giữ 58 công cụ, 23 lệnh ghi. Làm mới khám phá công cụ trong ChatGPT sau Update.
- test_chatgpt_bridge và test_mcp21 dùng tunnel, project và nguồn tải mô phỏng. Không tự đổi chế độ đang lưu khi nâng cấp.

## MCP 2.4 · Nguồn ảnh ChatGPT theo từng máy

- Chỉ chủ máy đổi attachment_mode khi MCP dừng. Cấu hình cũ mặc định strict. Bật flexible trong Kết nối ChatGPT nếu cần nhận ảnh từ CDN mới. Tắt quyền tài nguyên hoặc điều khiển và lưu sẽ đưa về strict. get_app_overview trả strict, flexible hoặc disabled.
- Chỉ import_sticker nhận nguồn linh hoạt. Không coi file_id hay URL có chữ ký SAS là chứng nhận của OpenAI. Nguồn mới cần HTTPS công khai, không chuyển hướng sang host khác. Tài khoản Azure Blob mới cần SAS đọc một blob còn hạn. Giới hạn 10 lượt nguồn mới mỗi 60 giây trên tiến trình, kể cả tải lỗi sau khi qua kiểm tra URL. Không lưu host mới vào allowlist.
- Giữ 58 tool và schema fileParams. Test HTTP mô phỏng trong test_mcp21. Cần thử trên attachment mới của ChatGPT sau khi chủ máy bật chế độ linh hoạt.

## MCP 2.3 · Tách nền local cho ảnh sticker

- Sticker Studio và MCP dùng sticker_studio.create_diecut_sticker → sticker_background. Ảnh tĩnh auto giữ alpha, thử nền trắng nối mép rồi IS-Net ONNX CPU. YuNet kiểm tra mặt nếu có model local. GIF/WebP động và Lottie vẫn đi luồng riêng.
- Model tải lần đầu về %LOCALAPPDATA%/OpenReel/models, kiểm SHA-256. Giới hạn 4 luồng CPU, một lượt suy luận, nhả session sau 180 giây, cache 8 mask trong RAM. Không đưa model vào Git.
- Các tool import_sticker, create_sticker và import_asset dạng sticker thêm background_mode và quality tùy chọn. Đọc background và preview qua get_task_status. Khi CUTOUT_UNCERTAIN, hỏi trước khi đổi sang keep. Test ảnh mẫu thật local, MCP dùng attachment giả lập. Cần thử lại trên điện thoại thật sau cập nhật.

## MCP 2.2.2 · Chính sách nguồn ảnh ChatGPT

- Hai request import_sticker bị chặn ở validate_download_url. Tài khoản oaisdmntprindiasocentral được cho phép theo log và yêu cầu của chủ máy. Đã kiểm tra DNS công khai và TLS Azure, chưa xác nhận độc lập quyền sở hữu tài khoản của OpenAI.
- scripts/webapp/attachment_policy.py đọc attachment_sources.json khi khởi động. Giữ allowlist riêng theo tài khoản, không tin tiền tố và không áp dụng cho import_asset. Nếu có SAS, kiểm tra các trường quyền, loại tài nguyên, hạn dùng khi xuất hiện. Azure kiểm tra chữ ký. Không lưu URL. Giữ kiểm tra IP, TLS và giới hạn ảnh.
- test_mcp21 dùng HTTP mô phỏng. Cần xác nhận bằng tệp ChatGPT mới sau cập nhật. Không chạy lại các biên nhận cũ.

## MCP 2.2.1 · Nhập ảnh và lỗi tác vụ nền

- mcp_errors.py tạo thông báo theo mã an toàn. Tasks._background lưu stage, error, diagnostics và chỉ ghi tên hàm, số dòng, mã lỗi và ngữ cảnh đã chọn vào audit. Không đưa thông báo exception gốc, signed URL, file_id hoặc ảnh vào receipt. Không có migration cho lỗi cũ.
- mcp_assets.remote_image kiểm tra DNS/IP công khai, TLS, host cho phép và từng chuyển hướng. OPENREEL_ATTACHMENT_HOSTS chỉ dành cho tên miền chính xác đã xác minh. Không nhầm với OPENREEL_ASSET_HOSTS. Sticker tĩnh sửa hướng EXIF, rollback nếu lỗi gán hiệu ứng. Preview tải theo yêu cầu.
- Hai lần thất bại cũ ngày 18/12 không còn exception. Kiểm thử test_mcp21 bằng JPEG và ảnh động qua HTTP mô phỏng trong bản sao scripts. Cần xác minh hostname và việc chuyển tệp thực tế qua ChatGPT khi có request mới.

- Chống gửi trùng 60 giây dựa trên config_digest và tham số lệnh, bỏ thông số biến động như dung lượng trống trong preview.

## MCP 2.2 · Quyền theo phiên

- Chỉ dashboard managed bridge. Start tự động luôn manual. Chỉ localhost quản lý phiên autonomous, không lưu cờ xuống đĩa. Khi thêm lệnh ghi, đối chiếu AUTO_SCOPES, quyền discovery, policy và test_mcp21. Mặc định lệnh chưa phân loại không tự duyệt.
- Bridge.stop và theo dõi tiến trình Tunnel Client thu hồi phiên, link, tác vụ phụ và tunnel do MCP mở. Không đổi queue, render hoặc timeline. Khóa network_lock không được gọi ngược vào bridge.lock. Lệnh nền phải giữ sự kiện phiên ban đầu. Quyền riêng tư project, idempotency, log trước khi thực thi và giới hạn máy vẫn áp dụng.
- Test trong bản sao scripts, mock API ghi và Cloudflare. Chưa thử kết nối Internet thật, render 4K, OTP hoặc iPhone thật. Hướng dẫn ở mục 9 HUONG_DAN_TINH_NANG.md.

## Trạng thái MCP tích hợp 2.1

- Đọc mục 9 HUONG_DAN_TINH_NANG.md trước khi đổi quyền. Chỉ dashboard managed bridge, không đổi giao thức hai server độc lập. Thử trong bản sao scripts bằng test_mcp21 (kế thừa test_mcp_v2), test_chatgpt_bridge, test_ai_provider và các test longform. Test Quick dùng localhost với cloudflared giả.
- scripts/mcp_server/intent.py kiểm tra engine và lời, cấu hình theo job. Native viết mới, hybrid dùng brief và ràng buộc chữ, director khóa plan, saved đọc lời có sẵn. Schema plan 2.0 thêm visual_highlight và evidence tùy chọn, giữ digest cũ. Không thay đổi thuật toán cắt hoặc đặt trần thời lượng. Dự báo trên snapshot chỉ là ước lượng.
- Quyền tạm trong RAM một project, mất khi ngắt. Quyền assets mặc định tắt. scripts/webapp/mcp_assets.py xử lý ảnh, sticker, ZIP, nhập HTTPS. mcp_review.py cấp link theo tệp và chạy cổng preview riêng cho Quick OTP. Không bật tunnel, cấp quyền, chạy job thật để test tự động.
- Cần kiểm chứng riêng việc gửi file ChatGPT iPhone, OTP ngoài Internet và đối chiếu 4K A/B có đồng ý của chủ máy. Không coi thử nghiệm localhost là xác nhận hoạt động trên Internet.

- `scripts/webapp/tunnel_lifetime.py` dùng Windows Job Object có tên theo Tunnel ID để ngăn hai phiên trên cùng máy và tự đóng client khi server thoát. Khi kết nối, psutil chỉ dọn client mất tiến trình cha đúng file của bản cài, tham số bridge và Tunnel ID. Nếu còn chủ quản hoặc thuộc bản cài khác, báo xung đột. Không dùng chung Tunnel ID giữa hai máy. Không tác động cloudflared.
- Nếu thấy 403, xem thông báo trong 🔌 ChatGPT và đối chiếu lần nhận tools/list. Khóa phiên cũ có thể gây 403 dù Tunnel vẫn liên lạc được với OpenAI. Kiểm thử trên Windows bằng test_tunnel_lifetime và test_chatgpt_bridge.

- Mỗi PC khởi tạo danh sách theo quyền khi kết nối. Sáu công tắc cũ bật cho 44 tool, bật đủ gồm Internet và assets có 58 tool khi chính sách máy cho phép. Auto chỉ tự kết nối. So sánh manifest, thời điểm tools/list với plugin trước khi chẩn đoán. Xem hướng dẫn mục 9.
- `scripts/mcp_server/catalog.py` lấy schema từ pipeline và preset. `plans.py` kiểm tra và lưu từng revision vào 04_workspace/mcp_plans. `production.py` chốt cấu hình theo project, dùng đường run-all có sẵn. Job có director_plan_id khóa lời, kiểm lại nguồn lúc chạy. V1 chỉ tham khảo. Mốc hình nguồn chỉ hướng dẫn đặt lời ở cảnh còn tồn tại.
- `scripts/webapp/mcp_tasks.py` quản lý duyệt, biên nhận SQLite và phân tích thiếu khi rảnh. `mcp_access.py` xác thực Access riêng với Secure MCP Tunnel. Hai quyền Internet và duyệt từ xa mặc định tắt. Không đưa khóa, DB, dữ liệu project vào Git.
- Kiểm thử tách biệt bằng test_mcp_v2, test_chatgpt_bridge, test_mcp_server và các suite pipeline. Cần đối chiếu khi render thật, thử Cloudflare trên host đã bảo vệ và kiểm tra discovery trên từng máy.

## 1. Thông Tin Dự Án & Môi Trường Chạy

- **Repository:** `https://github.com/viphuygia/TikTok_OpenReel_AI`
- **Nhánh chính:** `main`
- **Hệ điều hành & Shell:** Windows (`PowerShell 5.1`, không dùng `&&` / `||`; dùng `;` và kiểm tra `$LASTEXITCODE`).
- **Python môi trường ảo:** `.\03_voice_clone\venv\Scripts\python.exe`
- **Web Dashboard:** Chạy tại `http://0.0.0.0:8000` (người dùng thường điều khiển từ PC và **iPhone Safari qua LAN**).
- **Lệnh chạy server (chỉ chạy khi chưa có server):**
  ```powershell
  .\03_voice_clone\venv\Scripts\python.exe -m uvicorn scripts.webapp.app:app --host 0.0.0.0 --port 8000
  ```

---

## 2. Quy Ước Làm Việc Bắt Buộc (Cả Codex & Antigravity)

1. Khi người dùng nói **"đánh giá"**, **"nghiên cứu"**, **"kiểm tra"**: **CHỈ** đọc, phân tích, tìm nguyên nhân và đề xuất. **TUYỆT ĐỐI KHÔNG** sửa file, không commit, không chạy render thử.
2. Khi người dùng nói **"OK, triển khai"**: thực hiện đúng kế hoạch đã thống nhất, chạy kiểm thử (unit test + kiểm tra giao diện PC & giả lập iPhone nếu sửa UI), cập nhật lại `PROJECT_STATE.md` khi có thay đổi kiến trúc/tính năng lớn, rồi commit và push `origin/main`.
3. **Không tự ý restart server** khi pipeline đang render; không chạm vào hàng đợi, checkpoint, `projects/` và video đã xuất của người dùng.
4. Đọc [AGENTS.md](AGENTS.md) và [DESIGN.md](DESIGN.md) trước mọi thay đổi giao diện (`#auto-pipeline-modal` là khung tham chiếu chuẩn).
5. Không tự ý thay đổi những tính năng ngoài phạm vi đã thống nhất; chủ động phản biện và báo lỗi liên quan nếu phát hiện.

---

## 3. Bản Đồ Kiến Trúc & File Chính

- **ChatGPT trên nhiều máy** — `scripts/webapp/chatgpt_bridge.py`, `scripts/mcp_server/managed.py`, `scripts/webapp/static/chatgpt-bridge.js`. Mỗi máy một Tunnel riêng, cài client Windows x64 v0.0.23 có kiểm SHA-256. Quản lý qua localhost, LAN chỉ xem trạng thái. Duyệt từ xa giới hạn cần Cloudflare Access và bật riêng. Đọc mục 9 của HUONG_DAN_TINH_NANG.md để kết nối. Các client STDIO/HTTP độc lập vẫn dùng bộ 9 công cụ riêng. Đường dẫn tạo việc đúng là POST /api/pipeline/run-all.
- Máy lưu ID, quyền, khóa DPAPI và sổ chống trùng SQLite ở `%LOCALAPPDATA%\OpenReel\<mã thư mục>` ngoài repo, không chuyển theo gói cấu hình. Đổi thư mục app cần thiết lập lại. Lệnh ghi chờ duyệt trên PC tối đa 5 phút, kiểm tra lại máy/tác vụ, dùng các hàm pipeline hiện có. Tắt mặc định ảnh, ghi kế hoạch, điều khiển và tự kết nối. Xem test `scripts/test_chatgpt_bridge.py`.

- **Dashboard & Cấu hình:**
  - [scripts/webapp/app.py](scripts/webapp/app.py) — FastAPI backend, queue/history, cấu hình project, API kho sticker, face privacy, xuất video.
  - [scripts/webapp/static/index.html](scripts/webapp/static/index.html) — Toàn bộ giao diện Dashboard (PC + iPhone Safari), `#auto-pipeline-modal`, Tab 11 Kho Sticker, Nhật ký & Kho Video.
  - [scripts/webapp/settings_transfer.py](scripts/webapp/settings_transfer.py) — Export/Import cấu hình và giọng mẫu khi chuyển máy.
  - [DESIGN.md](DESIGN.md) — Chuẩn dark theme, icon, màu chức năng, layout `#auto-pipeline-modal`.
- **AI Provider & Lõi Đạo Diễn:**
  - [scripts/ai_provider.py](scripts/ai_provider.py) & [scripts/ai_cli.py](scripts/ai_cli.py) — Gọi Codex CLI, Antigravity (`agy`), Gemini API, Persistent Codex App Server (feature-flagged, hard-kill fallback).
  - [scripts/director_services.py](scripts/director_services.py) — Facade dùng chung (`project_tools`, `media_tools`, `director_tools`, `production_tools`) có khóa an toàn theo project.
  - [scripts/style_dna.py](scripts/style_dna.py) — Style DNA, phân biệt kịch bản/giao diện.
- **Modular MCP Server (9 tools · tùy chọn):**
  - `scripts/mcp_server/` (`__init__.py`, `__main__.py`, `server.py`, `project_tools.py`, `media_tools.py`, `director_tools.py`, `production_tools.py`, `security.py`).
  - [start_mcp_stdio.bat](start_mcp_stdio.bat) (local STDIO) & [start_mcp_http_tunnel.bat](start_mcp_http_tunnel.bat) (HTTP Bearer Token cho OpenAI Secure MCP Tunnel).
- **Pipeline Video, Giọng Đọc, Che Mặt & Sticker:**
  - [scripts/longform_vlog.py](scripts/longform_vlog.py) — Dựng Vlog dài (chọn cảnh, chia chương, B-roll, âm thanh Auto-Duck, Series).
  - [scripts/narration_alignment.py](scripts/narration_alignment.py) — Đối chiếu lời AI theo hình ảnh/contact sheet.
  - [scripts/voice_engine.py](scripts/voice_engine.py) — F5-TTS Vietnamese Voice Clone, Edge TTS, Voice Persona (gán nhân vật + chống tráo giọng).
  - [scripts/face_privacy.py](scripts/face_privacy.py) — Nhận diện & che mặt/biển số; `DEFAULT_FACE_PRIVACY_CONFIG` dùng `style="emoji"`, `icon="random_person"`.
  - [scripts/sticker_studio.py](scripts/sticker_studio.py) — Xử lý sticker ảnh thật viền trắng, nạp sticker động (`.json` Lottie / `.webp` / `.gif`), 6 hiệu ứng động, đồng bộ Google Noto.
  - `remotion_studio/src/components/SharedLottieSticker.tsx` & `remotion_studio/src/templates/vlog/{VlogSpeakerBadge.tsx,types.ts}` — Render sticker & badge nhân vật trong Remotion/Vlog.

---

## 4. Tóm Tắt Các Nâng Cấp Lớn Gần Nhất (`0da166d` → `4c26066`)

> Giai đoạn từ `0da166d` đến `4c26066` (21 commit) đã hoàn tất và đã push lên `origin/main`:

- **Ổn định nền & chống mất dữ liệu (`260f9cd`, `48432fd`, `1688b9e`, `dcf981f`):**
  - Đổi viền lấp video dọc trong khung ngang sang nền đen chuẩn pillarbox (`260f9cd`).
  - Lưu `pipeline_queue_state.json` & `pipeline_job_history.json` bằng `flush()` + `os.fsync()`, có backup xoay vòng và tự cắt phần JSON lỗi nếu sập nguồn (`48432fd`).
  - Làm rõ thông báo mất kết nối Safari LAN (`1688b9e`) và tạo [HUONG_DAN_TINH_NANG.md](HUONG_DAN_TINH_NANG.md) để tra cứu nhanh bằng Gemini Chat (`dcf981f`).
- **Series & Hook Vlog GenZ (`17e9d37`, `f9dfc75`):**
  - Đồng bộ cấu hình che mặt giữa các điểm vào, khóa nhận diện Series và cải thiện hook mở đầu `vlog_genz` (`17e9d37`).
  - Tự sinh tiêu đề tập Series đồng nhất và đồng bộ cấu hình mặc định lúc xuất (`f9dfc75`).
- **AI Core & MCP Phase 0–3 (`457dd37` → `0fe0c94`):**
  - Tách `ai_provider.py` khỏi `app.py` (`457dd37`), tạo facade `director_services.py` (`07b9a49`), bổ sung Media Intel v2 audio energy profile & inspection sheet (`0f4fe94`).
  - Thêm Persistent Codex App Server có feature-flag + hard-kill fallback (`0b6494e`).
  - Xây dựng Modular 9-tool Thin MCP Server + bảo mật project-scoped / `local_only` / audit log (`5f9807f`), script STDIO & HTTP (`edb3678`), chuẩn hóa MCP job payload & tách `mcp_director_plan` (`0fe0c94`).
- **Sticker Studio, Voice Persona & Kho Video (`52beb75` → `391a511`):**
  - Sticker ảnh thật viền trắng + gán nhân vật cho giọng đọc + anti-swap guard chống tráo giọng nam/nữ (`52beb75`).
  - Thêm Tab 11 Kho Sticker, chọn sticker A/B ngay trong modal tạo video và lưu nháp chống mất khi bấm nhầm ra ngoài (`da886f2`).
  - Sửa 5 lỗi render sticker clip, hỗ trợ xem trước dạng động, lọc theo nhóm, tải lên trực tiếp & đồng bộ Google Noto (`e54a996`).
  - Hiện badge Vibe trên thẻ output Kho Video & bộ lọc theo Vibe (`9004fcf`).
  - Phân trang **10 sticker động/trang** kèm nút Trước/Sau (`17cc4e4`); bỏ gọi `/api/stickers` lúc boot và sửa lỗi tự nhảy tab khi tải lại (`391a511`).
- **Sửa lỗi FFmpeg & Đồng bộ cấu hình mới nhất (`6054bb5`, `4c26066`):**
  - Sửa deadlock FFmpeg `[a_master]`, ghi file xuất nguyên tử qua `.part.mp4`, thêm 6 hiệu ứng sticker động, kéo dài thời lượng hiện sticker nhân vật lên `2.85s` và dọn gọn Tab 11 (`6054bb5`).
  - Đặt mặc định che mặt là `😎 Dán Sticker Emoji` + `🎲 Random tất cả icon theo từng người`, tách che mặt theo từng project (bỏ khỏi `PIPELINE_DEFAULT_KEYS`, nhận diện cả `faces.json` cũ đã tùy chỉnh qua `has_saved_config`).
  - Trải phẳng `face_blur_*` / `plate_blur_*` khi mở `✏️ Sửa toàn bộ & Hậu kỳ` (`api_load_output_full_config`), tự làm mới danh sách mỗi lần mở bảng chọn sticker (không cần F5), và lưu/khôi phục bản nháp qua F5 cho cả Tạo mới lẫn `✏️ Sửa toàn bộ & Hậu kỳ` (`openreel_auto_modal_edit_draft_v1::<projectId>::<outputName>`) (`4c26066`).

---

## 5. Lệnh Kiểm Thử Chuẩn

- **Unit test Python (chạy riêng file liên quan hoặc cả nhóm trước khi commit):**
  ```powershell
  .\03_voice_clone\venv\Scripts\python.exe -m unittest scripts/test_speaker_persona_and_stickers.py -v
  ```
  Các file test chính trong `scripts/`:
  - `test_speaker_persona_and_stickers.py`, `test_series_and_genz_hook.py`, `test_pipeline_state_recovery.py`
  - `test_ai_provider.py`, `test_director_services.py`, `test_media_intel_v2.py`, `test_mcp_server.py`
  - `test_longform_narration_alignment.py`, `test_longform_portrait_layout.py`, `test_longform_speaker_stickers.py`, `test_face_emoji_mask.py`
  - `test_gpu_runtime.py`, `test_settings_transfer.py`, `test_settings_reset.py`
- **Kiểm tra giao diện (khi sửa HTML/JS/CSS):**
  - Dùng Playwright (`playwright-cli` hoặc script tạm) kiểm tra trên **PC `1280×800`** và **giả lập iPhone `390×844`**, kiểm tra console `0 errors`, không tràn ngang `#auto-pipeline-modal`, kiểm tra thao tác cuộn/lưu/khôi phục nháp; ghi rõ trong báo cáo nếu chưa kiểm trên iPhone thật.

---

## 6. Dữ Liệu Cục Bộ — TUYỆT ĐỐI KHÔNG Commit / Revert

Các file sau đang hoặc có thể tồn tại cục bộ trên máy làm việc (dữ liệu cá nhân, giọng mẫu, tài sản media người dùng tự đồng bộ, file build):
- `03_voice_clone/**/*.txt` (nội dung giọng mẫu)
- `global_banned_words.json`
- `06_assets_audio/bgm/*`, `06_assets_audio/sfx_*.wav`, `VlogIntro`, `VlogOutro`
- `assets/animated_stickers/*`, `assets/lottie_stickers/*`, `assets/stickers/*`
- `remotion_studio/src/components/lottieStickerManifest.ts` (đồng bộ Noto cục bộ), `remotion_studio/build/`
- `projects/`, `scripts/test_script_craft.py`

> Luôn dùng `git add <file_cụ_thể>` và kiểm tra `git diff --cached --stat` trước khi commit. Tuyệt đối không dùng `git add -A` hay `git checkout -- .`.

---

## 7. Hạng Mục Đang Theo Dõi / Kiểm Chứng Thêm

- Cần xác minh kết nối ChatGPT thật bằng hai Tunnel và hai tài khoản máy Windows sau khi người dùng cấu hình. Chưa tự điều phối nhiều máy hay chuyển nguyên liệu. Khi đổi bản Tunnel Client cần kiểm tra lại cờ CLI và cập nhật cả hai hash trong chatgpt_bridge.py.

1. Kiểm chứng thực tế bản `4c26066` trên **iPhone Safari thật qua LAN** (trước đó mới kiểm trên giả lập Playwright `390×844`).
2. Đo thực nghiệm mức tiết kiệm AI/token thực tế giữa các job có bật `narration_alignment` và `media_intel_v2`.
3. Tiếp tục theo dõi độ phủ lời chế độ **🔥 Dồn dập**, độ chính xác che mặt nhỏ/nghiêng/chuyển động nhanh và tối ưu tránh tải lại model GPU/VRAM không cần thiết.

---

## 8. Prompt Ngắn Khi Chuyển Phiên (Codex ↔ Antigravity)

Copy 3 dòng dưới đây để mở phiên mới trên Codex hoặc quay lại Antigravity:

```text
Hãy đọc AGENTS.md, DESIGN.md và PROJECT_STATE.md để nắm toàn bộ quy ước, kiến trúc và trạng thái mới nhất của repo TikTok_OpenReel_AI.
Chưa sửa code ngay — hãy kiểm tra git status, HEAD hiện tại và báo xác nhận đã tiếp quản xong ngữ cảnh để tôi giao việc tiếp.
```

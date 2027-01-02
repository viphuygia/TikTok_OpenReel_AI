---
name: TikTok OpenReel AI
description: Chuẩn giao diện dashboard vận hành video trên PC và iPhone.
colors:
  studio-bg: "#08090d"
  studio-panel: "#0e1017"
  studio-card: "#13161f"
  studio-border: "rgba(255,255,255,0.075)"
  studio-gold: "#e5c158"
  studio-accent: "#10b981"
  studio-accent-hover: "#34d399"
  studio-emerald: "#10b981"
  studio-rose: "#f43f5e"
  studio-amber: "#f59e0b"
typography:
  body:
    fontFamily: "Plus Jakarta Sans, Inter, system-ui, -apple-system, sans-serif"
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, monospace"
  dialog-title:
    fontSize: "1rem"
    fontWeight: 600
  mobile-input:
    fontSize: "1rem"
rounded:
  button: "0.5rem"
  group: "0.75rem"
  dialog: "1rem"
spacing:
  dialog-inset-mobile: "0.5rem"
  dialog-inset-desktop: "1rem"
---

# Chuẩn giao diện TikTok OpenReel AI

## Overview

Dashboard phục vụ việc chọn project, chỉnh cấu hình, quản lý hàng đợi và tìm đầu ra trên PC lẫn iPhone. Ưu tiên thao tác rõ ràng và dễ đối chiếu trạng thái. Tài liệu này áp dụng cho giao diện dashboard. DNA kênh, đồ họa trong MP4 và phong cách dựng thuộc phần cấu hình video riêng.

**Mẫu chuẩn cho hộp cài đặt là Cấu hình Tạo Video Auto** (ID auto-pipeline-modal) trong [giao diện dashboard](scripts/webapp/static/index.html). Đây là khung người dùng đã chọn làm mốc đối chiếu. Hộp output-meta-modal là mẫu bổ sung cho bảng chi tiết. Hộp resource-profile-modal là ví dụ về màu nhấn theo ngữ cảnh. Bảng ai-settings-modal dùng cùng kiểu khung trên iPhone, với nội dung thu gọn và vùng cuộn riêng.

## Colors

Dùng màu studio đã khai báo trong Tailwind nội tuyến. Giữ nền tối, viền zinc mảnh và chữ sáng. Đối chiếu vai trò với nút hiện có trước khi chọn màu mới.

| Vai trò | Mẫu trong app |
|---|---|
| Xác nhận chính, bắt đầu, gửi công việc | Emerald–teal ở nút btn-confirm-auto-pipeline. Mỗi hộp có một hành động chính dễ thấy. |
| Cấu hình phụ | Indigo cho Series, cyan cho lưu mặc định. Dùng nền nhạt và viền cùng tông. |
| Clip dài, tài nguyên, cảnh báo | Amber tại lựa chọn Clip Dài và hộp tài nguyên. Có chữ mô tả trạng thái để người dùng hiểu cả khi khó phân biệt màu. |
| Xóa và hành động nguy hiểm | Rose với nhãn hành động cụ thể. |
| Đã lưu, vô hiệu, đang tải | Chữ vẫn đủ đọc. Hạ độ nhấn của nút đang vô hiệu. |

## Typography

Dùng hệ sans của dashboard. Tiêu đề nổi hơn nhãn trường, nhãn trường nổi hơn mô tả. Dùng monospace cho tên file, số đo và mã định danh khi cần đối chiếu. Dùng cỡ chữ nhập liệu 16 px trên iPhone như quy tắc hiện có. Nhãn hành động bắt đầu bằng động từ và chỉ rõ đối tượng khi có thể nhầm.

## Layout

- **Khung hộp.** Đặt giữa màn hình trên lớp nền mờ, chừa lề hai bên từ p-2 trên điện thoại và sm:p-4 trên màn hình rộng. Dùng cấu trúc header, nội dung và footer của hộp Tạo Video Auto. Kiểu sát mép chỉ dành cho trải nghiệm có chủ đích, chẳng hạn trình xem media.
- **Chiều cao theo nội dung.** Khi các mục nâng cao đóng, hộp cao vừa nội dung. Khi cần thêm chỗ, phần giữa cuộn bên trong. Tiêu đề, nút Đóng và nút hành động chính vẫn truy cập được. Tính theo chiều cao khả dụng khi bàn phím iPhone mở.
- **Một cột trên điện thoại.** Nhãn, trường nhập, trạng thái và nút kiểm tra đi theo chiều đọc. Nút chính và nút Đóng có thể dùng vùng chạm tối thiểu 44 px và giữ cùng kiểu nút, bán kính và lề. Chỉ tăng số cột khi đủ chỗ.
- **Trạng thái đặt cạnh hành động.** Kết quả kiểm tra nằm cạnh nhà cung cấp. Phạm vi lưu nằm cạnh nút Lưu. Project đích và trạng thái bản nháp phải nhìn được trước thao tác có tác động.

## Elevation & Depth

Hộp chuẩn nổi lên bằng nền phủ bg-black/85, viền mảnh và bóng shadow-2xl, như hộp Tạo Video Auto. Dùng studio-bg, studio-panel và studio-card để tạo phân cấp. Footer có viền ngăn phía trên giúp nhận ra vùng nội dung cuộn.

## Shapes

Dùng rounded-2xl cho khung hộp, rounded-xl cho nhóm và nút chính, rounded-lg cho nút Đóng và các điều khiển nhỏ. Dùng chip gọn cho trạng thái cần đọc nhanh. Các nhóm thu gọn dùng cùng kiểu hàng, dấu mở/đóng và trạng thái focus.

## Components

**Hộp cài đặt.** Nút Đóng trung tính ở bên phải tiêu đề. Nội dung chứa lựa chọn, nhóm cấu hình và phản hồi. Footer có hành động chính. Dùng lại khung mẫu trước khi tạo biến thể. Các hộp cấu hình dài hoặc hộp chọn tài nguyên (`#auto-pipeline-modal`, `#sticker-picker-modal`) **không tự đóng khi bấm ra nền ngoài** để tránh mất thao tác dở trên PC và iPhone; `#auto-pipeline-modal` tự lưu nháp cục bộ (`localStorage`) khi tạo mới cho đến khi xác nhận gửi hoặc người dùng xóa nháp.

**Cấu hình AI.** Chỉ hiện nhóm của nhà cung cấp đang chọn. Trạng thái phát hiện CLI, xác thực và kiểm tra kết nối đặt ngay cạnh tên nhà cung cấp. Model, CLI dự phòng và Gemini API nằm trong các nhóm thu gọn. Phân biệt rõ cấu hình đã lưu cho tác vụ mới và thay đổi chưa lưu. Cảnh báo ghi rõ việc kiểm tra diễn ra trên máy chạy app.

**Kiểm tra kết nối.** Tách trạng thái phát hiện ban đầu, trạng thái đang kiểm tra, kết quả lần bấm và cấu hình đã lưu. Giữ kết quả ngay cạnh nút sau khi yêu cầu kết thúc. Dùng chữ cùng icon và màu trạng thái. Khi đổi nhà cung cấp hoặc model, ẩn kết quả của cấu hình trước đó. Khi máy chủ báo chưa sẵn sàng, đặt cảnh báo về tác vụ mới cạnh nút Lưu.

**Cấu hình clip dài.** Vibe nội dung là Bước 3 riêng, rộng toàn khối. Hiện thứ tự vibe đã chọn và số tác vụ dự kiến trước khi gửi. Bước 4 chứa khung hình, lời thoại và âm thanh dùng chung. Một vibe đã chọn phải có cùng kết quả ở Thêm tác vụ và Bắt đầu.

**Cấu hình và đầu ra.** Nêu phạm vi chung, riêng project hoặc gắn với một tác vụ. Dùng nhãn Clip ngắn, Clip dài hoặc Chưa xác định theo bằng chứng. Hiện độc lập trạng thái ảnh bìa, nội dung đăng và cấu hình gốc.

## Do's and Don'ts

Trước khi sửa giao diện, chọn thành phần đang chạy có cùng vai trò. Với hộp cài đặt, dùng Tạo Video Auto làm mẫu mặc định. Đối chiếu mẫu và bản sửa ở cùng kích thước trước khi bàn giao.

- **Hình thức** — kiểm tra lề, bo góc, viền, tiêu đề, nút và cách nhóm thông tin. Khoảng trống lớn từ nội dung gập tới footer cho thấy hộp đang cao quá mức.
- **iPhone** — kiểm tra ở 320 px và khoảng 390 px, cả khi nhóm nâng cao đóng và mở. Thử bàn phím, cuộn, Đóng và Lưu. Ghi rõ nếu chỉ thử trên giả lập.
- **Trạng thái** — kiểm tra tải, lỗi, chưa có dữ liệu, chưa lưu, đã lưu và vô hiệu khi có liên quan. Kiểm tra nhãn dài, focus, vùng chạm và phản hồi.
- **Thử lại kết nối** — mô phỏng hai lần trả cùng một lỗi, rồi một lần thành công. Cả hai lần lỗi phải hiện phản hồi riêng và kết quả thành công phải cập nhật cảnh báo. Thử đổi model hoặc nhà cung cấp trong lúc chờ để xác nhận kết quả cũ không bị hiểu nhầm là của lựa chọn mới.
- **Tác động** — kiểm tra project đích, phạm vi lưu và payload vào hàng đợi. Với thay đổi UX thuần, đối chiếu hành vi xuất video với bản trước.
- Nếu cần lệch mẫu, nêu rõ lý do và cho xem biến thể trước khi dùng nó ở các màn khác.

## Mobile PWA Standalone (0% ảnh hưởng giao diện PC)

- Trình duyệt PC thông thường không chịu bất kỳ thay đổi bố cục nào (`#pwa-bottom-nav` mặc định `display: none`).
- Chỉ khi mở từ Màn hình chính điện thoại (`display-mode: standalone` hoặc class `html.pwa-standalone` trên iOS Safari) ở `max-width: 767px`:
  - Thanh chắn `#pwa-status-bar-shield`, `body > header` và dải tab `.mobile-scroll-row` đều đồng nhất nền `#09090b` (tắt `backdrop-filter` trên header ở standalone mobile để loại bỏ đường phân cách lệch màu dưới Dynamic Island).
  - Trong `#auto-pipeline-modal`, cung cấp nút 1 chạm `#auto-fx-tier` (`minimal` / `balanced` / `viral`) đồng bộ các trường mật độ hiệu ứng mà không xóa bất kỳ ID cũ nào.
  - Thanh tab ngang `.mobile-scroll-row` có mặt nạ mờ cạnh phải + `scroll-snap-type: x proximity` để không bị cắt gãy chữ thô trên iPhone.
  - Áp đồng bộ vùng an toàn (`--pwa-sat`, `--pwa-sab`, `--pwa-sal`, `--pwa-sar`) và `max-height: calc(100dvh - var(--pwa-sat) - var(--pwa-sab) - 1rem)` cho **toàn bộ** `.fixed.inset-0` modal và `dialog[open]` để header/footer không bị che bởi Dynamic Island hay thanh Home.
  - Thanh điều hướng đáy 5 nút `#pwa-bottom-nav` dùng nền kính mờ `rgba(9,9,11,0.88)` + `border-top` mảnh, icon SVG nét đồng bộ `20×20` (`stroke-width="1.85"`, bỏ emoji), tab active đánh dấu bằng vạch emerald mảnh phía trên (không đóng khung hộp), nút giữa `Tạo Auto` dạng pill `40×28` gradient emerald-teal gọn gàng, kèm đệm `var(--pwa-sab)` và nâng `#toast-box` lên trên thanh đáy.
  - Trên mobile, `#auto-modal-active-proj-pill` xếp xuống dưới tiêu đề `<h3>Cấu Hình Tạo Video Auto</h3>` để cả hai đọc trọn chữ không bị cắt `...`.
- `sw.js` dùng chiến lược network-first cho shell/icon và **bỏ qua hoàn toàn** `/api/*`, mọi đường dẫn video/media và request `Range` để không bao giờ phục vụ trạng thái cũ hay lỗi phát video.
- Nút preset `#btn-viral-60s-preset` (`🔥 Preset 60s Hook`) đặt gọn trong header nhóm `#longform-config-box` thay vì thanh header chung của `#auto-pipeline-modal` để không cắt tiêu đề trên iPhone.

## Obsidian Pro-Studio (`v110` + Nano Banana 3 Visual Assets)

- **Hệ bề mặt & viền mảnh:** Nền chính `#08090d` kết hợp lớp nền khí quyển cực dịu `scripts/webapp/static/ui/studio_bg_ambient.jpg` (`body::before`, cố định, không chặn tương tác). Panel `#0e1017`, card `#13161f`, viền mảnh `rgba(255,255,255,0.075)` và viền sáng cạnh trên `inset 0 1px 0 rgba(255,255,255,0.055)`.
- **Giảm nhiễu viền cầu vồng:** Pill trạng thái và tab điều hướng dùng tông obsidian trung tính; tab active dùng nền kính chuyển sắc emerald-champagne (`#10b981` + `#e5c158`), chỉ giữ màu chữ/dot/nút chính mang nghĩa chức năng.
- **Tài nguyên Nano Banana 3 cục bộ (`scripts/webapp/static/ui/`):**
  - `studio_mark.png` (`512×512`): Biểu tượng khẩu độ + prism vàng champagne trong hộp Thiết lập kênh.
  - `studio_bg_ambient.jpg` (`1920×1080`): Nền obsidian ánh vàng/lục cực nhẹ cho toàn dashboard.
  - `empty_studio_reel.png` (`512×512`): Minh họa trạng thái trống của Kho Video Output (`05_output/`).
- **Typography:** Ghép cặp `Plus Jakarta Sans` (UI/tiêu đề) và `JetBrains Mono` (`tabular-nums` cho số đếm, thời lượng, phần trăm, dung lượng).
- **Cuộn modal trên màn hình nhỏ:** `#channel-profile-modal` dùng `max-h-[calc(100dvh-1rem)] overflow-y-auto` trên khung trong để không cắt nút Lưu/Đóng ở `320×568`.

## Output-Centric Studio & Navigation (`v119.8`)

- **Thanh điều hướng tinh gọn:** Đưa `🎬 Kho Video` (`tab6`) lên ngay cạnh `📁 Nguyên Liệu`; gom 3 tab ít dùng/di sản (`tab4` Kịch Bản AI, `tab5` Xuất Video Ngắn Legacy, `tab3` Style DNA) vào menu nổi `⋯ Nâng cao` (`#nav-more-menu`) mà vẫn giữ nguyên toàn bộ ID và badge tiến độ. Thanh đáy iPhone `#pwa-bottom-nav` chuyển nút vị trí 2 từ `Kịch bản` sang `Nhật ký` (`tab10`).
- **Thẻ video Output gọn gàng:** Giữ nổi bật `MiHu Agent`, **`🎬 Review thoại & Đổi cảnh`**, `Tải MP4 / Lưu iPhone / 480p` và nút Chốt ổn (với bản nháp). Gom 9 thao tác hậu kỳ/quản lý file phụ vào `<details>⚙️ Hậu kỳ, Xuất lại & Quản lý file</details>`.
- **Hộp `#output-studio-modal`:** Theo đúng khung `#auto-pipeline-modal` (`bg-black/85`, `rounded-2xl`, `max-h-[calc(100dvh-1rem)]`, không tự đóng khi bấm nền ngoài). Gồm trình phát dính trên cùng + 2 tab: **`🎙️ Giọng đọc & Cảm xúc`** (highlight inline tag, lọc nhân vật/tag/bị bỏ qua, nhảy mốc giây, copy text) và **`✂️ Đổi / Xóa cảnh (Giữ 100% giọng)`** (Time-Locked Swap, picker clip nội tuyến, cảnh báo tiếng gốc / AE Cutout).

## Unified Project Tab, Sticker Project Picker & Style DNA v2 (`v119.9`)

- **Thanh điều hướng 7 tab chính + `⋯ Nâng cao`:** Gộp `Nguyên Liệu` (`tab1`) vào **`📁 Project` (`tab8`)** thành nơi duy nhất quản lý Project, Upload iPhone/PC, SMB Share, ngăn gập tải link URL, danh sách clip thô và thẻ Quét Mặt/Biển Số (giữ nguyên toàn bộ DOM ID & chuyển hướng tự động `switchTab('tab1') → 'tab8'`). Thanh đáy iPhone đổi slot 1 sang `Project` (`tab8`).
- **Sticker từ ảnh Project (`tab11`):** Tích hợp bộ chọn ảnh trực tiếp từ `Ảnh đẹp` / `Ảnh kỷ niệm` / `Nguyên liệu`, hỗ trợ tách hàng loạt và khung **`✂️ Tách người`** 1 chạm (YuNet chọn khuôn mặt → cắt bán thân → IS-Net tách nền local → viền trắng → gán hiệu ứng động).
- **Style DNA v2 (`tab3` + `#auto-style-preset`):** Thư viện nhiều preset JSON (`assets/style_presets/`) tự đo nhịp cắt thật (ASL), tốc độ nói (WPS) và màu nhấn; dùng trực tiếp cho cả Video Dài lẫn Video Ngắn ngay trong `#auto-pipeline-modal`.

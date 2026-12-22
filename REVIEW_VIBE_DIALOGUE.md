# Vibe và đối thoại nhóm

## Đánh giá của GPT‑6.3 Astra trước khi triển khai

Commit `8bfe38e` đã tách một phần nhịp cắt hình khỏi mật độ lời bình. Dữ liệu render YEP cũ cho thấy mỗi vibe chỉ đổi từ 2 đến 4 góc trên 42 cảnh. Đạo diễn chỉ được so một số cảnh và mỗi vị trí có tối đa hai phương án. Tính cách tự do có thể bị hiểu nhầm thành tên hai người. Prompt đối thoại còn ví dụ cố định và yêu cầu hiệu ứng ngay cả khi SFX tắt. Giới hạn độ dài cảnh tối thiểu vẫn khiến một số vibe có nhịp hình gần nhau.

## Đối chiếu sau thay đổi

| Phát hiện | Thay đổi | Cần xác minh |
| --- | --- | --- |
| Nhầm tính cách thành tên | Giữ tên khai báo riêng, chỉ suy tên từ mẫu cũ có dấu `&` với hai cụm ngắn | Kiểm tra thêm các cấu hình cũ do người dùng tự nhập |
| Ít cảnh ứng viên | Có thể so thêm góc C trong phần nguồn còn trống. Số vị trí tăng theo số chương, tối đa 12 | So lại render YEP cùng brief và thời lượng |
| Đối thoại mặc định A/B | Vlog dài nhận thêm khách mời C/D. TTS, phụ đề và sticker bật mép nhận mã người nói | Nghe các giọng clone và đo VRAM trên máy thực tế |
| Chỉ dẫn hiệu ứng lệch cấu hình | Có mức Tự động theo vibe, bộ phối vẫn lọc theo lựa chọn và vùng tiếng được bảo vệ | Kiểm tra hiệu ứng nghe được trên bản xuất |
| Khó dùng lại tính cách | Kho nhân vật trong Giọng Mẫu lưu giọng, tính cách và sticker. Tác vụ giữ bản sao cấu hình khách mời | Kiểm tra thao tác trên iPhone và chạy lại bản xuất |
| MCP giới hạn hai người | Production options nhận khách mời và Director Plan nhận C/D. Bước kiểm tra đối chiếu dàn giọng | Xác nhận khám phá schema trên kết nối đang dùng sau khi cập nhật |

Phản ứng ngắn dùng lượt thoại tuần tự, với ngắt và diễn xuất theo cơ chế hiện có. Chồng hai giọng AI, kiểm duyệt tự động thành phẩm và benchmark chất lượng trên YEP chưa hoàn tất.

Kiểm thử Flexible V3 dùng bốn giọng mô phỏng, xác minh lượt thoại, phụ đề và thông tin người nói. Cú pháp JavaScript đã được kiểm tra. Phiên Chrome thử giao diện tự động hết thời gian, nên bố cục và thao tác trên PC và iPhone còn cần xác minh.

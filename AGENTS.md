# Hướng dẫn phát triển TikTok OpenReel AI

- Trước mọi thay đổi giao diện dashboard, đọc [DESIGN.md](DESIGN.md) và xem thành phần đang chạy có cùng vai trò. Với hộp cài đặt, lấy #auto-pipeline-modal trong scripts/webapp/static/index.html làm mẫu khung mặc định.
- Tái sử dụng cấu trúc, màu chức năng và kiểu điều khiển hiện có. Nếu chủ đích thay mẫu chung, cập nhật DESIGN.md cùng thay đổi và giải thích phạm vi tác động.
- Trước khi bàn giao thay đổi giao diện, đối chiếu với mẫu trên PC và kích thước iPhone. Kiểm tra các trạng thái, thao tác cuộn, bàn phím và Lưu có liên quan. Ghi rõ nếu chỉ kiểm tra trên giả lập.
- Khi yêu cầu chỉ thay đổi UX, kiểm tra phạm vi lưu, dữ liệu gửi vào hàng đợi và hành vi xuất video qua các điểm vào hiện có.

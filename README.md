# Tìm kiếm ảnh cây thân gỗ với SQL Server

Bài tập lớn Hệ cơ sở dữ liệu đa phương tiện PTIT · Nhóm 26 · Phần 3–5

## 1. Tạo cơ sở dữ liệu trong SSMS

1. Mở SQL Server Management Studio (SSMS) và kết nối đến instance đang chạy bằng **Windows Authentication**. Tên thường dùng là `localhost` cho instance mặc định hoặc `localhost\MSSQLSERVER01` cho instance đặt tên MSSQLSERVER01.
2. Mở `schema.sql` và bấm **Execute**. Script tạo cơ sở dữ liệu `TreeRetrievalPTIT26` cùng bốn bảng `dbo.plant_family`, `dbo.species`, `dbo.tree_image`, `dbo.image_feature`. Nếu CSDL đã tồn tại từ bản trước, script bổ sung bảng họ và khóa ngoại vào `species`, giữ các ảnh và đặc trưng đã nhập. Tài khoản chạy script cần quyền tạo CSDL mới hoặc sửa lược đồ CSDL hiện có.
3. Sau khi nạp ảnh, chạy `check_catalog.sql` trong SSMS để xem số loài, số ảnh, số bộ đặc trưng, phân bố theo loài và kiểm tra ràng buộc.

## 2. Cài thư viện và nạp ảnh

Dùng Python 3.11–3.13, Microsoft ODBC Driver 18 for SQL Server và PowerShell mở tại thư mục chứa `catalog.py`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:TREE_SQLSERVER_CONNECTION = 'Driver={ODBC Driver 18 for SQL Server};Server=localhost;Database=TreeRetrievalPTIT26;Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;'
.\.venv\Scripts\python.exe catalog.py index .\data_sample
```

Sửa giá trị `Server` theo tên instance trong SSMS. Ví dụ kết nối ở trên dành cho **SQL Server local** dùng chứng chỉ tự ký. Với máy chủ có chứng chỉ tin cậy, đặt `TrustServerCertificate=no`. Chạy các lệnh tiếp theo trong cùng cửa sổ PowerShell để dùng biến kết nối đã đặt.

`data_sample` chứa 93 PNG theo thư mục nhãn. Thuật toán dự kiến nhập 85 ảnh và 19 nhãn sau khi loại 8 tệp trùng khác nhãn. Có thể thay `.\data_sample` bằng đường dẫn đến `Wood_Tree_Dataset` đầy đủ. `--replace` ghi lại toàn bộ danh mục trong CSDL đích. Dừng demo, kiểm tra đúng tên CSDL rồi mới chạy tùy chọn đó khi cần đổi bộ ảnh.

Nếu đã nạp ảnh từ bản trước, chạy `catalog.py assign-families` sau khi chạy lại `schema.sql`. Lệnh này chỉ gắn họ cho loài đang thiếu nhãn họ. Bước `index` tự gắn họ cho dữ liệu mới.

## 3. Đánh giá và demo

```powershell
.\.venv\Scripts\python.exe catalog.py evaluate
.\.venv\Scripts\python.exe serve.py --gallery-only
```

Mở [http://127.0.0.1:8765](http://127.0.0.1:8765), chọn `results_sqlserver/query.png` và bấm **Tìm 5 ảnh tương đồng**. Sau đó mở bảng giải thích điểm để xem hình dạng, màu, kết cấu và SIFT. Chế độ `--gallery-only` loại các ảnh giữ riêng khỏi tập tra cứu. Chạy `serve.py` để tìm trên tất cả ảnh đã nạp.

Để demo lọc họ, tải ảnh mẫu Keo `results_reference/query.png` rồi chọn **Fabaceae**. Hệ thống xếp hạng tối đa 5 ảnh thuộc họ đã chọn, sau khi loại ảnh trùng truy vấn. Chọn **Tất cả họ** để tìm toàn bộ ảnh theo độ tương đồng. Người dùng chọn họ dựa trên thông tin đã biết về ảnh truy vấn.

`families.csv` có ánh xạ từ 17 nhãn thư mục mẫu sang họ thực vật theo các tên khoa học tham chiếu. Các ánh xạ mô tả cách diễn giải nhãn thư mục. Hai nhãn `Rosewood` và `Rubber Tree` chờ xác minh tên khoa học và vẫn có thể xuất hiện khi tìm toàn bộ ảnh. Với dữ liệu của nhóm, bổ sung nhãn thư mục chính xác vào CSV rồi chạy `assign-families` và khởi động lại demo. Nguồn phân loại tham chiếu là [Plants of the World Online của Kew](https://powo.science.kew.org/).

`results_reference` là kết quả thuật toán đo trước khi chuyển CSDL. Có thể dùng `results_reference/query.png` làm ảnh truy vấn mẫu. `evaluate` ghi mới ảnh và kết quả thực đo từ dữ liệu SQL Server vào `results_sqlserver`.

| Tệp | Vai trò |
| --- | --- |
| `schema.sql`, `check_catalog.sql` | Tạo lược đồ T-SQL và truy vấn kiểm tra dữ liệu |
| `sqlserver.py` | Kết nối ODBC, ghi danh mục và đọc ảnh |
| `features.py` | Mặt nạ, hình dạng, LBP, GLCM, màu sắc và SIFT |
| `catalog.py` | Nhập ảnh, tra cứu chính xác và đánh giá |
| `serve.py`, `index.html` | Giao diện tải ảnh, xếp hạng và giải thích điểm |

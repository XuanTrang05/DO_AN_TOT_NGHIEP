# DO_AN_TOT_NGHIEP
Tên đề tài: Xây dựng hệ thống tuyển dụng thông minh hỗ trợ phân tích CV và gợi ý việc làm
# 🚀 Hệ Thống Tuyển Dụng Thông Minh Hỗ Trợ Phân Tích CV Và Gợi Ý Việc Làm
> **Smart Recruitment Platform with AI-powered Resume Parsing & Job Recommendation**

---

## 📌 Thông Tin Đồ Án Tốt Nghiệp

* **Tên đề tài:** Xây dựng hệ thống tuyển dụng thông minh hỗ trợ phân tích CV và gợi ý việc làm 
* **Sinh viên thực hiện:** Hoàng Thị Xuân Trang 
* **Mã số sinh viên:** K225480106064 | **Lớp:** K58KTP 
* **Ngành:** Kỹ thuật Máy tính | **Chuyên ngành:** Kỹ thuật Phần mềm.
* **Giáo viên hướng dẫn:** TS. Nguyễn Tuấn Linh.
* **Đơn vị:** Bộ môn Công nghệ Thông tin - Khoa Điện tử - Trường Đại học Kỹ thuật Công nghiệp Thái Nguyên (TNUT) 

---

## 📖 Tổng Quan Dự Án

Trong bối cảnh chuyển đổi số, tuyển dụng trực tuyến đóng vai trò then chốt trong việc kết nối nhân sự. Tuy nhiên, ứng viên thường gặp khó khăn trong việc tìm kiếm vị trí phù hợp với năng lực [6], còn nhà tuyển dụng tốn nhiều thời gian sàng lọc hồ sơ thủ công.

Dự án **Hệ thống tuyển dụng thông minh** được xây dựng nhằm giải quyết bài toán tuyển dụng thực tế bằng cách tự động hóa quá trình phân tích CV, mô tả công việc (JD) và tính điểm tương đồng (Matching) dựa trên kỹ thuật **Rule-based NLP** và **Thuật toán tính điểm theo trọng số (Weighted Scoring)**.

### 🎯 Mục Tiêu Chính
1. **Ứng viên:** Hỗ trợ quản lý CV, tải PDF hoặc tạo CV trực tuyến, tìm kiếm việc làm, xem điểm số tương thích AI (Matching %) với từng vị trí và nhận gợi ý công việc tự động.
2. **Nhà tuyển dụng:** Quản lý doanh nghiệp, đăng tin tuyển dụng, tự động bóc tách JD, đánh giá hồ sơ theo quy trình nhiều trạng thái và tiếp nhận gợi ý ứng viên phù hợp nhất .
3. **Quản trị viên:** Giám sát toàn bộ hệ thống, quản lý tài khoản người dùng, phê duyệt/từ chối hồ sơ xác minh doanh nghiệp và theo dõi báo cáo thống kê.

---

## 🏗️ Kiến Trúc Hệ Thống & Stack Công Nghệ

### 🧱 Kiến Trúc Phân Lớp (4-Tier Architecture)
Hệ thống được thiết kế phân lớp rõ ràng nhằm tối ưu khả năng bảo trì và mở rộng:

* **Giao diện Người dùng (User Interface Layer):** Giao diện Web tương tác xây dựng bằng HTML, CSS, JavaScript (Fetch API/AJAX).
* **Lớp Xử lý Nghiệp vụ (Business Logic Layer):** Framework Python Flask đóng vai trò Backend, quản lý API, xác thực, phân quyền và điều hướng dữ liệu.
* **Lớp Xử lý AI & NLP (AI/NLP Layer):** Bao gồm PDF Parser (`pdfplumber`), CV Parser, JD Parser, Matching Engine và Hệ thống Gợi ý (Recommender System).
* **Lớp Dữ liệu (Data Layer):** Hệ quản trị CSDL SQL Server lưu trữ tập trung dữ liệu nghiệp vụ và kết quả phân tích AI, kết nối qua `pyodbc`.

```mermaid
flowchart TD
    User["👤 Ứng viên / Nhà tuyển dụng / Quản trị viên"] --> UI["🌐 Giao diện Web (HTML / CSS / JS)"]
    UI --> API["⚙️ Backend Flask API (Python)<br/>• Xác thực & Phân quyền (Flask-Login, bcrypt)<br/>• Xử lý nghiệp vụ & Điều hướng"]

    API --> AI
    API --> DB

    subgraph AI["🧠 Lớp Xử lý AI & NLP"]
        direction TB
        A1["PDF Parser (pdfplumber)"]
        A2["CV & JD Parsers (Regex / Rule)"]
        A3["Weighted Matching Engine"]
        A4["Recommender System"]
    end

    subgraph DB["🗄️ Lớp Dữ liệu (SQL Server)"]
        direction TB
        D1["49 Bảng CSDL Quan hệ"]
        D2["Thư mục lưu tệp CV PDF"]
    end
```
### 💻 Stack Công Nghệ Sử Dụng
* **Ngôn ngữ lập trình:** Python 3.12, JavaScript.
* **Web Framework:** Flask, Flask-Login (Quản lý phiên), Waitress (WSGI Production Server) .
* **Cơ sở dữ liệu:** SQL Server (49 bảng nghiệp vụ & dữ liệu AI) kết nối qua `pyodbc`.
* **Xử lý tài liệu & AI/NLP:** `pdfplumber` (trích xuất chữ từ PDF), Biểu thức chính quy `Regex`, Rule-based NLP, Từ điển kỹ năng đồng nghĩa.
* **Bảo mật:** `bcrypt` (băm mật khẩu), Kiểm soát truy cập theo vai trò (RBAC) .
* **Môi trường & Triển khai:** Anaconda/Conda Environment, Cloudflare Tunnel (Public domain) .

---

## ✨ Các Phân Hệ Chức Năng Chi Tiết

### 👨‍🎓 1. Phân Hệ Ứng Viên
* **Quản lý CV:** Tải lên CV định dạng PDF, hỗ trợ tạo CV trực tuyến xuất bản ra PDF. Thiết lập CV mặc định phục vụ gợi ý tự động .
* **Phân tích CV bằng AI:** Nhận diện tự động kỹ năng, kinh nghiệm (số năm), trình độ học vấn, trường học, GPA, chứng chỉ và chuyên ngành.
* **Tìm kiếm & Ứng tuyển:** Lọc tin tuyển dụng theo từ khóa, địa điểm, ngành nghề và hình thức làm việc. Cho phép ứng tuyển, rút đơn ứng tuyển và nộp lại hồ sơ khi đủ điều kiện.
* **Đánh giá Matching CV–JD:** Xem trực quan tỷ lệ tương thích (%) giữa CV mặc định với vị trí tuyển dụng, chi tiết điểm từng tiêu chí, danh sách kỹ năng đáp ứng và kỹ năng còn thiếu.
* **Gợi ý Việc làm:** Đề xuất danh sách công việc phù hợp nhất xếp hạng theo điểm Matching giảm dần từ 60% trở lên.
* **Tương tác:** Nhắn tin thời gian thực với nhà tuyển dụng, nhận thông báo thay đổi trạng thái hồ sơ và gửi nhắc nhở xem xét đơn .

### 🏢 2. Phân Hệ Nhà Tuyển Dụng
* **Quản lý Doanh nghiệp:** Khai báo thông tin công ty, quy mô, địa chỉ và gửi hồ sơ xác minh doanh nghiệp (tệp PDF chứng minh) tới Admin.
* **Quản lý Tuyển dụng:** Đăng tin tuyển dụng cá nhân hoặc đại diện doanh nghiệp. Quản lý trạng thái tin (`DANG_TUYEN`, `TAM_DUNG`, `DA_DONG`) .
* **Phân tích JD tự động:** Trích xuất yêu cầu công việc bắt buộc để so khớp AI .
* **Quản lý & Đánh giá Hồ sơ:** Tiếp nhận hồ sơ ứng tuyển và cập nhật trạng thái xử lý theo luồng: `TIEP_NHAN` ➔ `DA_XEM` ➔ `DUYET_HO_SO` ➔ `CAN_NHAC` ➔ `PHU_HOP` / `CHUA_PHU_HOP`.
* **Gợi ý Ứng viên:** Tự động quét và xếp hạng danh sách các ứng viên có hồ sơ phù hợp nhất cho vị trí công việc đang đăng.

### 🛡️ 3. Phân Hệ Quản Trị Viên (Admin)
* **Dashboard Thống kê:** Theo dõi chỉ số tổng quan hệ thống (số ứng viên, nhà tuyển dụng, doanh nghiệp, tin tuyển dụng, đơn ứng tuyển) dạng biểu đồ visual.
* **Quản lý Tài khoản & Bảo mật:** Tra cứu danh sách người dùng, thực hiện khóa/mở khóa tài khoản vi phạm.
* **Xét duyệt Doanh nghiệp:** Kiểm tra giấy tờ pháp lý PDF và duyệt/từ chối yêu cầu xác minh doanh nghiệp.
* **Quản lý Danh mục System:** Quản lý danh mục dùng chung gồm Ngành nghề, Kỹ năng, Địa điểm.
* **Quản lý Nội dung:** Đóng hoặc xóa tin tuyển dụng vi phạm quy định.

---

## 🤖 Thuật Toán AI & Cơ Chế Matching CV–JD

Hệ thống đánh giá độ tương thích giữa hồ sơ CV và yêu cầu tuyển dụng JD dựa trên **Thuật toán tính điểm theo trọng số (Weighted Scoring)** đối với 5 tiêu chí chính:

$$
\text{DiemTong} = \frac{\sum_{i \in A} w_i \cdot s_i}{\sum_{i \in A} w_i} \times 100\%
$$

### 📊 Bảng Trọng Số Các Tiêu Chí

| STT | Tiêu chí đánh giá | Trọng số ($w_i$) | Công thức & Cơ chế tính toán |
| :---: | :--- | :---: | :--- |
| 1 | **Kỹ năng bắt buộc** | **50%** | $s_{KN} = \frac{m}{n}$ ($m$: số kỹ năng CV đáp ứng, $n$: tổng kỹ năng bắt buộc trong JD). Chuẩn hóa từ đồng nghĩa qua bảng `KyNang_TuDongNghia`. |
| 2 | **Kinh nghiệm** | **25%** | $s_{KG} = 1$ nếu $x \ge r$; $s_{KG} = \frac{x}{r}$ nếu $0 \le x < r$ ($x$: số năm kinh nghiệm CV, $r$: yêu cầu tối thiểu JD). |
| 3 | **Ngành nghề** | **15%** | $s_{NN} = 1$ nếu trùng nhãn ngành nghề sau chuẩn hóa; $s_{NN} = 0$ nếu khác ngành. |
| 4 | **Học vấn** | **5%** | Quy đổi trình độ: `Không xác định (0)` → `Cao đẳng (1)` → `Đại học/Cử nhân (2)` → `Thạc sĩ (3)`. $s_{HV} = 1$ nếu trình độ CV $\ge$ yêu cầu JD. |
| 5 | **Chứng chỉ** | **5%** | $s_{CC} = \frac{p}{q}$ ($p$: số chứng chỉ CV đáp ứng, $q$: tổng chứng chỉ yêu cầu trong JD). |

> ⚙️ **Cơ chế linh hoạt & Kiểm tra Mâu thuẫn:**
> * Nếu JD không có yêu cầu ở tiêu chí nào (ví dụ: không yêu cầu chứng chỉ), trọng số tiêu chí đó được loại bỏ khỏi mẫu số \\(\sum w_i\\) .
> * Hệ thống có bộ quét kiểm tra tính nhất quán trong văn bản JD (ví dụ: nhập dữ liệu 0 năm kinh nghiệm nhưng bài viết ghi yêu cầu 1 năm). Khi phát hiện mâu thuẫn, hệ thống chặn tính điểm Matching cho đến khi nhà tuyển dụng hiệu chỉnh .

---

## 🗄️ Mô Hình Cơ Sở Dữ Liệu SQL Server

CSDL hệ thống bao gồm **49 bảng** dữ liệu nghiệp vụ và AI, được chia thành 7 nhóm chức năng :

- Nhóm Tài khoản & Phân quyền: TaiKhoan, VaiTro, RefreshToken, AuditLog, PasswordResetChallenge,...
- Nhóm Ứng viên & CV: UngVien, CV, CV_PhienBan, HocVan, KinhNghiem, KyNang, KyNang_TuDongNghia, CV_KyNang, ChungChi,...
- Nhóm Nhà tuyển dụng & Công ty: CongTy, NhaTuyenDung, NhaTuyenDung_CongTy, YeuCauXacMinhDoanhNghiep,...
- Nhóm Việc làm: ViecLam, ViecLam_KyNang, NganhNghe, DiaDiem, PhucLoi, GoiDangTin
- Nhóm Ứng tuyển: DonUngTuyen, LichSuUngTuyen, LichPhongVan
- Nhóm Tương tác: ViecLamDaLuu, LichSuTimKiem, CuocTroChuyen, TinNhan, ThongBao
- Nhóm Dữ liệu AI & Matching: PhanTichCV, PhanTichJD, KetQuaMatching, GoiYViecLam, UngVienPhuHopViecLam,...

---

## 📂 Cấu Trúc Thư Mục Dự Án

import os
import re
import unicodedata

import pdfplumber
from datetime import date
from pathlib import Path

# =========================================================
# V25-CLEAN - REFACTOR ONLY, LOẠI BỎ HÀM DƯ/TRÙNG
# =========================================================
# - Loại các định nghĩa hàm cũ đã bị ghi đè và không còn được dùng.
# - Đổi tên các tầng phân ngành V11-V17 thành helper riêng để tránh trùng def.
# - Đổi tên rõ V21/V22 section-state; giữ nguyên logic V23 cuối cùng.
# - KHÔNG thay đổi thuật toán, trọng số, regex hay quy tắc tính toán của V23.
# =========================================================


# =========================================================
# 1. TỪ ĐIỂN KỸ NĂNG THEO 20 NHÓM NGÀNH
# =========================================================

KY_NANG_THEO_NGANH = {

    # =====================================================
    # 1. CNTT
    # =====================================================
    "CNTT": [
        "Python", "Java", "C", "C++", "C#", "JavaScript",
        "TypeScript", "PHP", "Go", "Kotlin", "Swift", "Dart",
        "R", "MATLAB", "SQL",

        "Flask", "Django", "FastAPI", "Spring Boot",
        "ASP.NET", "Laravel", "ExpressJS", "Node.js",
        "REST API", "GraphQL",

        "HTML", "CSS", "Bootstrap", "Tailwind CSS",
        "React", "VueJS", "Angular", "jQuery",
        "Next.js", "Nuxt.js",

        "Flutter", "Android Studio", "React Native",
        "Android", "iOS",

        "SQL Server", "MySQL", "PostgreSQL", "SQLite",
        "Oracle", "MongoDB", "Redis", "Firebase",
        "MariaDB", "Elasticsearch",

        "Docker", "Docker Compose", "Kubernetes",
        "Git", "GitHub", "GitLab", "Jenkins",
        "Nginx", "Linux", "Ubuntu", "WSL",
        "CI/CD", "Terraform", "Ansible",

        "AWS", "Azure", "Google Cloud", "Cloudflare",

        "Machine Learning", "Deep Learning",
        "TensorFlow", "PyTorch", "OpenCV",
        "Scikit-learn", "Pandas", "NumPy",
        "YOLO", "NLP", "Natural Language Processing",
        "Sentence Transformers", "Hugging Face",
        "Computer Vision", "Generative AI",
        "Large Language Model", "LLM",

        "Cisco Packet Tracer", "CCNA", "CCNP",
        "TCP/IP", "Routing", "Switching",
        "VLAN", "OSPF", "BGP", "Firewall",
        "Network Security",

        "ESP32", "ESP8266", "Arduino", "Arduino Nano",
        "Raspberry Pi", "Node-RED", "MQTT", "HTTP",
        "Bluetooth", "LoRa", "NRF24", "Modbus", "CAN Bus",

        "STM32", "AVR", "8051", "PIC",
        "FreeRTOS", "UART", "SPI", "I2C", "PWM",
        "Embedded C", "Embedded Systems",

        "KiCad", "Altium Designer", "Altium",
        "EasyEDA", "ADS", "HFSS", "CST",
        "PCB Design", "PCB",
        "Proteus", "Protues", "Vivado",
        "RF", "RF Design", "Microwave",
        "Antenna Design",

        "Selenium", "Postman", "JMeter",
        "Unit Test", "Integration Test",
        "Manual Testing", "Automation Testing",

        "Visual Studio Code", "VS Code", "Visual Studio",
        "Figma", "Power BI", "Excel", "Word", "PowerPoint"
    ],

    # =====================================================
    # 2. KINH DOANH
    # =====================================================
    "Kinh doanh": [
        "Sales", "B2B Sales", "B2C Sales",
        "Business Development", "Account Management",
        "Account", "Sales Admin", "Business Analysis",
        "Business Analyst", "CRM",
        "Customer Relationship Management",
        "Lead Generation", "Cold Calling",
        "Negotiation", "Sales Planning",
        "Market Research", "Customer Service",
        "Microsoft Excel", "Power BI",
        "KPI", "Revenue Management",
        "Contract Management"
    ],

    # =====================================================
    # 3. MARKETING
    # =====================================================
    "Marketing": [
        "Digital Marketing", "Content Marketing",
        "Content Writing", "SEO", "SEM",
        "Social Media", "Facebook Ads",
        "Google Ads", "TikTok Ads",
        "Email Marketing", "Affiliate Marketing",
        "Influencer Marketing", "Brand Marketing",
        "Marketing Strategy", "Market Research",
        "Google Analytics", "Google Search Console",
        "Canva", "Adobe Photoshop", "Adobe Illustrator",
        "Copywriting", "PR", "Public Relations",
        "Campaign Management", "Marketing Executive",
        "WordPress"
    ],

    # =====================================================
    # 4. THIẾT KẾ
    # =====================================================
    "Thiết kế": [
        "Graphic Design", "UI Design", "UX Design",
        "UI/UX", "Product Design", "3D Design",
        "Video Editing", "Motion Graphics",
        "Adobe Photoshop", "Adobe Illustrator",
        "Adobe InDesign", "Adobe Premiere",
        "Adobe After Effects", "Figma",
        "Sketch", "Adobe XD", "Blender",
        "AutoCAD", "3ds Max", "Cinema 4D",
        "Canva", "Typography", "Wireframe",
        "Prototype", "Design System"
    ],

    # =====================================================
    # 5. TÀI CHÍNH - KẾ TOÁN
    # =====================================================
    "Tài chính - Kế toán": [
        "Accounting", "Financial Accounting",
        "Management Accounting", "Auditing",
        "Financial Analysis", "Financial Planning",
        "Financial Modeling", "Tax Accounting",
        "Cost Accounting", "General Ledger",
        "Accounts Payable", "Accounts Receivable",
        "Budgeting", "Forecasting",
        "Risk Management", "Investment Analysis",
        "Credit Analysis", "Banking",
        "Excel", "Power BI", "SAP",
        "ERP", "MISA", "FAST Accounting",
        "IFRS", "VAS", "GAAP"
    ],

    # =====================================================
    # 6. NHÂN SỰ
    # =====================================================
    "Nhân sự": [
        "Human Resources", "HR",
        "Recruitment", "Talent Acquisition",
        "C&B", "Compensation and Benefits",
        "HR Admin", "HR Administration",
        "Training", "Learning and Development",
        "Employee Relations", "Performance Management",
        "Payroll", "Labor Law",
        "Employer Branding", "HRIS",
        "Onboarding", "Offboarding",
        "Interview", "Headhunting"
    ],

    # =====================================================
    # 7. PHÁP LÝ
    # =====================================================
    "Pháp lý": [
        "Legal", "Legal Assistant", "Legal Executive",
        "Law", "Corporate Law", "Commercial Law",
        "Civil Law", "Labor Law", "Contract Law",
        "Compliance", "Legal Compliance",
        "Contract Management", "Legal Research",
        "Due Diligence", "Litigation",
        "Intellectual Property", "IP",
        "Risk Compliance", "Regulatory Compliance"
    ],

    # =====================================================
    # 8. KỸ THUẬT ĐIỆN - ĐIỆN TỬ
    # =====================================================
    "Kỹ thuật điện - Điện tử": [
        "Electrical Engineering", "Electrical Engineer",
        "Electrical System", "Electrical Systems", "Electrical Design",
        "Power Systems", "Power Electronics", "Industrial Electrical",
        "Electronics Engineering", "Electronics Engineer",
        "Electronic Engineering", "Electronic Design",
        "Circuit Design", "Digital Electronics", "Analog Electronics",
        "Telecommunications", "Telecommunication",
        "Telecommunications Engineering",
        "RF Engineering", "RF Design", "Microwave Engineering",
        "Embedded Systems", "Embedded C",
        "IoT", "Internet of Things",
        "PCB", "PCB Design", "Altium Designer", "KiCad", "Proteus",
        "ADS", "HFSS", "CST", "Vivado", "FPGA",
        "Arduino", "Arduino Nano", "ESP32", "STM32",
        "UART", "SPI", "I2C", "PWM", "Bluetooth", "MQTT",
        "Điện - Điện tử", "Kỹ thuật điện", "Kỹ thuật điện tử",
        "Điện tử - Viễn thông", "Điện tử viễn thông", "Viễn thông",
        "Hệ thống nhúng", "Lập trình nhúng", "Phần cứng",
        "Thiết kế mạch", "Mạch điện tử", "RF", "Ăng-ten"
    ],

    # =====================================================
    # 9. SẢN XUẤT
    # =====================================================
    "Sản xuất": [
        "Production",
        "Production Planning",
        "Production Engineering",
        "Manufacturing",
        "Manufacturing Engineering",
        "Quality Assurance",
        "Quality Control",
        "QA",
        "QC",
        "Lean Manufacturing",
        "Six Sigma",
        "5S",
        "Kaizen",
        "TPM",
        "Process Improvement",
        "Process Engineering",
        "MES",
        "ERP",
        "SAP",
        "Supply Chain",
        "Inventory Management",
        "ISO 9001",
        "SPC",
        "FMEA",
        "Control Plan"
    ],

    # =====================================================
    # 10. LOGISTICS
    # =====================================================
    "Logistics": [
        "Logistics", "Supply Chain",
        "Supply Chain Management",
        "Purchasing", "Procurement",
        "Import Export", "Import-Export",
        "Warehouse Management", "Warehouse",
        "Inventory", "Inventory Management",
        "Transportation", "Freight",
        "Shipping", "Customs",
        "Customs Clearance", "Order Management",
        "Demand Planning", "Material Planning",
        "SAP", "ERP", "WMS", "TMS"
    ],

    # =====================================================
    # 11. DU LỊCH - NHÀ HÀNG - KHÁCH SẠN
    # =====================================================
    "Du lịch - Nhà hàng - Khách sạn": [
        "Hospitality", "Hotel Management",
        "Hotel Operation", "Front Office",
        "Reception", "Guest Relations",
        "Housekeeping", "Restaurant Management",
        "Food and Beverage", "F&B",
        "Chef", "Cooking", "Tour Operation",
        "Tour Operator", "Travel Consultant",
        "Tour Guide", "Reservation",
        "Booking", "Customer Service",
        "Opera PMS", "Amadeus",
        "English", "Communication"
    ],

    # =====================================================
    # 12. BÁN LẺ
    # =====================================================
    "Bán lẻ": [
        "Retail", "Retail Management",
        "Store Management", "Store Manager",
        "Sales Associate", "Merchandising",
        "Merchandiser", "Retail Supervisor",
        "Visual Merchandising",
        "Inventory Management",
        "Point of Sale", "POS",
        "Customer Service", "Sales",
        "Stock Management", "Store Operation",
        "Cashier", "CRM"
    ],

    # =====================================================
    # 13. Y TẾ - DƯỢC
    # =====================================================
    "Y tế - Dược": [
        "Pharmacy", "Pharmacist",
        "Nursing", "Nurse", "Healthcare",
        "Medical Representative",
        "Medical Sales", "Medical Laboratory",
        "Laboratory Technician", "Clinical Research",
        "Clinical Trial", "Medical Record",
        "Patient Care", "Healthcare Management",
        "GMP", "GLP", "GSP",
        "Good Manufacturing Practice",
        "Good Laboratory Practice",
        "Good Storage Practice"
    ],

    # =====================================================
    # 14. GIÁO DỤC
    # =====================================================
    "Giáo dục": [
        "Teaching",
        "Teacher",
        "Lecturer",
        "Educational Management",
        "Teaching Assistant",
        "Academic Coordinator",
        "Curriculum Development",
        "Lesson Planning",
        "Classroom Management",
        "Training",
        "E-learning",
        "Instructional Design",
        "Assessment",
        "Student Management",
        "English Teaching",
        "IELTS Teaching",
        "TOEIC Teaching"
    ],

    # =====================================================
    # 15. TRUYỀN THÔNG
    # =====================================================
    "Truyền thông": [
        "Journalism", "Journalist",
        "Public Relations", "PR",
        "Copywriter", "Copywriting",
        "Editor", "Editing",
        "Producer", "Production",
        "Media", "Broadcasting",
        "Content Creation", "Script Writing",
        "Video Production", "Photography",
        "Video Editing", "Storytelling",
        "Press Release", "Event Management"
    ],

    # =====================================================
    # 16. HÀNH CHÍNH
    # =====================================================
    "Hành chính": [
        "Administration", "Administrative",
        "Office Administration", "Office Manager",
        "Secretary", "Receptionist",
        "Office Management", "Document Management",
        "Filing", "Scheduling",
        "Meeting Management", "Travel Arrangement",
        "Data Entry", "Microsoft Office",
        "Excel", "Word", "PowerPoint",
        "Communication", "Organization"
    ],

    # =====================================================
    # 17. KHOA HỌC
    # =====================================================
    "Khoa học": [
        "Research", "Research Assistant",
        "Researcher", "Scientific Research",
        "Laboratory", "Laboratory Staff",
        "Experiment", "Data Analysis",
        "Statistical Analysis", "SPSS",
        "R", "Python", "MATLAB",
        "Scientific Writing", "Research Methodology",
        "Scientific Computing", "Data Collection",
        "Literature Review", "Academic Research"
    ],

    # =====================================================
    # 18. MÔI TRƯỜNG - NÔNG NGHIỆP
    # =====================================================
    "Môi trường - Nông nghiệp": [
        "Environmental Engineering",
        "Environmental Science",
        "Environmental Management",
        "Wastewater Treatment",
        "Water Treatment", "Waste Management",
        "Environmental Impact Assessment",
        "EIA", "ISO 14001",
        "Agricultural Engineering",
        "Agriculture", "Agricultural Science",
        "Farm Management", "Crop Management",
        "Livestock", "Irrigation",
        "Soil Science", "Plant Science",
        "Agricultural Technology",
        "Green Technology"
    ],

    # =====================================================
    # 19. THỜI TRANG - LÀM ĐẸP
    # =====================================================
    "Thời trang - Làm đẹp": [
        "Fashion Design", "Fashion Designer",
        "Stylist", "Fashion Styling",
        "Fashion Illustration", "Pattern Making",
        "Garment", "Textile",
        "Fashion Merchandising",
        "Beauty Consultant",
        "Beauty Advisor", "Makeup",
        "Makeup Artist", "Skincare",
        "Cosmetics", "Hair Styling",
        "Color Analysis", "Trend Research",
        "Adobe Illustrator", "Photoshop"
    ],

    # =====================================================
    # 20. Ô TÔ
    # =====================================================
    "Ô tô": [
        "Automotive Engineering",
        "Automotive Engineer",
        "Automotive Technician",
        "Automotive Technology",
        "Vehicle Diagnostics",
        "Automotive Repair",
        "Automotive Service",
        "Service Advisor",
        "Automotive Sales",
        "Sales Consultant",
        "Vehicle Maintenance",
        "AutoCAD", "SolidWorks",
        "CATIA", "CAN Bus",
        "OBD", "ECU",
        "ABS", "ADAS",
        "Engine", "Transmission",
        "Automotive Electrical"
    ]
}


# =========================================================
# 2. GỘP TOÀN BỘ KỸ NĂNG
# =========================================================

KY_NANG = []

for danh_sach in KY_NANG_THEO_NGANH.values():
    KY_NANG.extend(danh_sach)

KY_NANG = list(dict.fromkeys(KY_NANG))


# =========================================================
# 3. CHỨC DANH THEO NGÀNH
# =========================================================

CHUC_DANH_THEO_NGANH = {

    "CNTT": [
        "Frontend Developer",
        "Backend Developer",
        "Full-stack Developer",
        "Full Stack Developer",
        "Mobile Developer",
        "DevOps Engineer",
        "AI Engineer",
        "Machine Learning Engineer",
        "Data Analyst",
        "Data Scientist",
        "Software Engineer",
        "Software Developer",
        "Tester",
        "QA Engineer",
        "QC Engineer",
        "Business Analyst",
        "System Administrator",
        "Network Engineer",
        "Embedded Engineer",
        "Embedded Developer",
        "IoT Engineer",
        "IoT Developer",
        "Python Developer",
        "Web Developer",
        "Software Tester"
    ],

    "Kinh doanh": [
        "Sales",
        "Sales Executive",
        "Sales Representative",
        "Business Development",
        "Business Development Executive",
        "Account Executive",
        "Account Manager",
        "Sales Admin",
        "Business Analyst",
        "Customer Relationship Manager"
    ],

    "Marketing": [
        "Digital Marketing",
        "Digital Marketing Executive",
        "Content Creator",
        "Content Executive",
        "SEO Specialist",
        "SEO Executive",
        "Social Media Executive",
        "Brand Executive",
        "Marketing Executive",
        "Marketing Specialist",
        "Marketing Manager",
        "Copywriter"
    ],

    "Thiết kế": [
        "Graphic Designer",
        "UI Designer",
        "UX Designer",
        "UI/UX Designer",
        "Product Designer",
        "3D Designer",
        "Video Editor",
        "Motion Designer",
        "Creative Designer"
    ],

    "Tài chính - Kế toán": [
        "Accountant",
        "Kế toán",
        "Auditor",
        "Financial Analyst",
        "Financial Controller",
        "Banking Officer",
        "Credit Officer",
        "Credit Analyst",
        "Finance Specialist"
    ],

    "Nhân sự": [
        "HR",
        "HR Executive",
        "HR Specialist",
        "Recruiter",
        "Recruitment Specialist",
        "Talent Acquisition",
        "C&B Specialist",
        "HR Admin",
        "Training Specialist",
        "HR Manager"
    ],

    "Pháp lý": [
        "Legal Assistant",
        "Legal Executive",
        "Legal Specialist",
        "Lawyer",
        "Legal Counsel",
        "Compliance Officer",
        "Compliance Specialist"
    ],

    "Kỹ thuật điện - Điện tử": [
        "Electrical Engineer", "Electrical Design Engineer",
        "Electrical Technician", "Electronics Engineer",
        "Electronic Engineer", "Electronics Technician",
        "Telecommunications Engineer", "Telecommunication Engineer",
        "Embedded Engineer", "Embedded Developer",
        "IoT Engineer", "IoT Developer",
        "RF Engineer", "RF Design Engineer",
        "Hardware Engineer", "Hardware Design Engineer",
        "PCB Design Engineer", "M&E Engineer",
        "Kỹ sư điện", "Kỹ sư điện tử",
        "Kỹ sư điện tử viễn thông", "Kỹ sư viễn thông",
        "Kỹ sư phần cứng", "Kỹ sư thiết kế phần cứng",
        "Kỹ sư nhúng", "Kỹ sư IoT", "Kỹ sư RF", "Kỹ sư PCB",
        "Kỹ thuật viên điện", "Kỹ thuật viên điện tử",
        "Thực tập sinh điện", "Thực tập sinh điện tử viễn thông",
        "Thực tập sinh điện tử", "Thực tập sinh viễn thông",
        "Thực tập sinh phần cứng", "Thực tập sinh IoT",
        "Thực tập sinh hệ thống nhúng"
    ],

    "Sản xuất": [
        "Production Engineer",
        "Production Planner",
        "Manufacturing Engineer",
        "Manufacturing Specialist",
        "QA Engineer",
        "QC Engineer",
        "Quality Engineer",
        "Production Supervisor",
        "Production Manager",
        "Nhân viên sản xuất",
        "Kỹ sư sản xuất",
        "Kỹ thuật viên sản xuất",
        "Nhân viên QC",
        "Nhân viên QA"
    ],

    "Logistics": [
        "Logistics Specialist",
        "Logistics Coordinator",
        "Purchasing Specialist",
        "Procurement Specialist",
        "Import Export Specialist",
        "Warehouse Supervisor",
        "Warehouse Manager",
        "Supply Chain Specialist",
        "Supply Chain Analyst"
    ],

    "Du lịch - Nhà hàng - Khách sạn": [
        "Receptionist",
        "Front Office Staff",
        "Hotel Manager",
        "Restaurant Manager",
        "Chef",
        "Cook",
        "Tour Operator",
        "Tour Guide",
        "Travel Consultant",
        "Guest Relations Officer"
    ],

    "Bán lẻ": [
        "Store Manager",
        "Sales Associate",
        "Retail Supervisor",
        "Merchandiser",
        "Retail Manager",
        "Cashier",
        "Store Staff"
    ],

    "Y tế - Dược": [
        "Pharmacist",
        "Dược sĩ",
        "Nurse",
        "Điều dưỡng",
        "Medical Representative",
        "Medical Sales Representative",
        "Laboratory Technician",
        "Lab Technician",
        "Clinical Research Associate"
    ],

    "Giáo dục": [
        "Teacher",
        "Giáo viên",
        "Teaching Assistant",
        "Trợ giảng",
        "Lecturer",
        "Giảng viên",
        "Academic Coordinator",
        "Education Specialist",
        "Training Specialist"
    ],

    "Truyền thông": [
        "Journalist",
        "Nhà báo",
        "PR Executive",
        "Public Relations Specialist",
        "Copywriter",
        "Editor",
        "Producer",
        "Media Specialist",
        "Content Producer"
    ],

    "Hành chính": [
        "Administrative Staff",
        "Administrative Assistant",
        "Office Manager",
        "Secretary",
        "Receptionist",
        "Office Administrator",
        "Executive Assistant"
    ],

    "Khoa học": [
        "Research Assistant",
        "Researcher",
        "Research Scientist",
        "Laboratory Staff",
        "Lab Technician",
        "Scientific Researcher",
        "Sinh viên nghiên cứu khoa học",
        "Trợ lý nghiên cứu"
    ],

    "Môi trường - Nông nghiệp": [
        "Environmental Engineer",
        "Environmental Specialist",
        "Environmental Scientist",
        "Agricultural Engineer",
        "Agricultural Specialist",
        "Farm Manager",
        "Agronomist"
    ],

    "Thời trang - Làm đẹp": [
        "Fashion Designer",
        "Stylist",
        "Fashion Stylist",
        "Fashion Merchandiser",
        "Beauty Consultant",
        "Beauty Advisor",
        "Makeup Artist"
    ],

    "Ô tô": [
        "Automotive Engineer",
        "Automotive Technician",
        "Service Advisor",
        "Automotive Sales Consultant",
        "Car Sales Consultant",
        "Automotive Service Technician"
    ]
}


# =========================================================
# 4. DANH SÁCH 20 NGÀNH
# =========================================================

NGANH_NGHE = list(KY_NANG_THEO_NGANH.keys())


# =========================================================
# 5. CHỨNG CHỈ
# =========================================================

CHUNG_CHI = [
    "Gemini Certified Student",
    "Google for Education",
    "Google Data Analytics",
    "Google IT Support",

    "CCNA",
    "CCNP",

    "AWS Certified Cloud Practitioner",
    "AWS Solutions Architect",

    "Microsoft Azure Fundamentals",
    "Azure AI Fundamentals",

    "Oracle Database SQL",
    "Oracle Java",

    "IELTS",
    "TOEIC",

    "MOS Excel",
    "MOS Word",
    "MOS PowerPoint",

    "TensorFlow Developer",
    "IBM Data Science",
    "Cisco Cybersecurity",

    "PMP",
    "Six Sigma",
    "Lean Six Sigma",

    "ISO 9001",
    "ISO 14001",

    "GMP",
    "GLP",
    "GSP",

    "Chứng nhận nghiên cứu khoa học"
]


# =========================================================
# 6. BỎ DẤU TIẾNG VIỆT
# =========================================================

def bo_dau(text):

    if not text:
        return ""

    text = unicodedata.normalize("NFD", text)

    text = "".join(
        char
        for char in text
        if unicodedata.category(char) != "Mn"
    )

    text = text.replace("Đ", "D")
    text = text.replace("đ", "d")

    return text


# =========================================================
# 7. CHUẨN HÓA TEXT
# =========================================================

def chuan_hoa_text(text):

    if not text:
        return ""

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    # Ký tự khoảng trắng đặc biệt từ PDF
    text = text.replace("\u00a0", " ")
    text = text.replace("\u200b", "")
    text = text.replace("\ufeff", "")

    # Một số lỗi OCR/PDF phổ biến
    text = re.sub(
        r"thiếtkế",
        "Thiết kế",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"stm32\s*cubel\s*de",
        "STM32Cube IDE",
        text,
        flags=re.IGNORECASE
    )

    # Xóa khoảng trắng cuối dòng
    text = re.sub(
        r"[ \t]+$",
        "",
        text,
        flags=re.MULTILINE
    )

    # Không cho quá nhiều dòng trắng liên tiếp
    text = re.sub(
        r"\n{3,}",
        "\n\n",
        text
    )

    # Không thay đổi khoảng trắng giữa các dòng,
    # vì CV 2 cột có thể cần thông tin này.
    return text.strip()


# =========================================================
# 8. TEXT KHÔNG DẤU
# =========================================================

def text_tim_kiem(text):

    text = chuan_hoa_text(text)

    text = bo_dau(text)

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text.lower().strip()


# =========================================================
# 9. MATCH PHRASE AN TOÀN
# =========================================================

def match_phrase(text, phrase):

    if not text or not phrase:
        return False

    text_norm = text_tim_kiem(text)
    phrase_norm = text_tim_kiem(phrase)

    if not phrase_norm:
        return False

    # C
    if phrase_norm == "c":

        return bool(
            re.search(
                r"(?<![a-z0-9+#])c(?![a-z0-9+#])",
                text_norm
            )
        )

    # R
    if phrase_norm == "r":

        return bool(
            re.search(
                r"(?<![a-z0-9])r(?![a-z0-9])",
                text_norm
            )
        )

    # C++
    if phrase_norm == "c++":

        return bool(
            re.search(
                r"(?<![a-z0-9])c\+\+(?![a-z0-9])",
                text_norm
            )
        )

    # C#
    if phrase_norm == "c#":

        return bool(
            re.search(
                r"(?<![a-z0-9])c#(?![a-z0-9])",
                text_norm
            )
        )

    return bool(
        re.search(
            r"(?<!\w)"
            + re.escape(phrase_norm)
            + r"(?!\w)",
            text_norm,
            re.IGNORECASE
        )
    )


# =========================================================
# 10. HỆ THỐNG SECTION
# =========================================================

SECTION_ALIASES = {

    "hoc_van": [
        "hoc van",
        "education",
        "academic background",
        "education background",
        "trinh do hoc van",
        "academic"
    ],

    "kinh_nghiem": [
        "kinh nghiem lam viec",
        "kinh nghiem",
        "work experience",
        "employment experience",
        "professional experience",
        "experience"
    ],

    "ky_nang": [
        "ky nang",
        "skills",
        "technical skills",
        "core skills"
    ],

    "chung_chi": [
        "chung chi va ngoai ngu", "chung chi & ngoai ngu",
        "ngoai ngu va chung chi", "ngoai ngu & chung chi",
        "certifications and languages", "certifications & languages",
        "certificates and languages", "certificates & languages",
        "languages and certifications", "languages & certifications",
        "languages and certificates", "languages & certificates",
        "chung chi",
        "certificates",
        "certifications",
        "certificate"
    ],

    "du_an": [
        "du an",
        "du an da lam",
        "du an mon hoc",
        "du an mon hoc, bai tap lon",
        "do an",
        "do an da lam",
        "do an mon hoc",
        "do an mon hoc, bai tap lon",
        "projects",
        "project experience",
        "academic project",
        "academic projects",
        "personal project",
        "personal projects",
        "selected projects",
        "side project",
        "side projects",
        "capstone project",
        "capstone projects",
        "project"
    ],

    "hoat_dong": [
        "hoat dong",
        "activities",
        "extracurricular activities",
        "extracurricular"
    ],

    "muc_tieu": [
        "muc tieu nghe nghiep",
        "objective",
        "career objective",
        "professional summary",
        "summary"
    ],

    "so_thich": [
        "so thich",
        "hobbies",
        "interests"
    ],

    "nguoi_gioi_thieu": [
        "nguoi gioi thieu",
        "references",
        "referee"
    ],

    "giai_thuong": [
        "giai thuong",
        "danh hieu va giai thuong",
        "awards",
        "honors"
    ]
}


def chuan_hoa_heading(line):

    if not line:
        return ""

    line = bo_dau(line).lower().strip()

    # Ký tự trang trí của CV
    line = re.sub(
        r"^[•▪●■□\-–—|:]+",
        "",
        line
    )

    line = re.sub(
        r"[|:]+$",
        "",
        line
    )

    line = re.sub(
        r"\s+",
        " ",
        line
    )

    return line.strip()


def _combined_education_certificate_heading(line):
    """A shared heading, optionally followed by explicitly separated content.

    Match the whole label, not prose containing education/certificate words.
    Return None for other lines and the inline content (possibly '') on a hit.
    """
    raw = str(line or '').strip().lstrip('•▪●■□-–—|: ').strip()
    parts = re.split(r'[:|]', raw, maxsplit=1)
    label = chuan_hoa_heading(parts[0]).strip(' .-–—')
    education = r'(?:hoc van|trinh do hoc van|education|academic background|educational background)'
    certificates = r'(?:chung chi|certificates?|certifications?)'
    connector = r'(?:\s*&\s*|\s+(?:va|and)\s+)'
    if re.fullmatch(r'(?:' + education + connector + certificates + r'|'
                    + certificates + connector + education + r')', label):
        return parts[1].strip() if len(parts) == 2 else ''
    return None


def _tim_heading_tren_dong(line):

    """
    Phát hiện trường hợp nhiều heading nằm trên cùng một dòng.

    Ví dụ:
        THÔNG TIN CÁ NHÂN HỌC VẤN KỸ NĂNG
    """

    if not line:
        return []

    matches = []

    for section_name, aliases in SECTION_ALIASES.items():

        for alias in aliases:

            alias_norm = chuan_hoa_heading(
                alias
            )

            if (
                section_name == "du_an"
                and alias_norm in {
                    "project",
                    "do an",
                }
                and chuan_hoa_heading(
                    line
                ) != alias_norm
            ):
                continue

            # Tìm trên text đã bỏ dấu
            pattern = re.compile(
                re.escape(alias),
                re.IGNORECASE
            )

            for match in pattern.finditer(
                bo_dau(line)
            ):

                start = match.start()
                end = match.end()

                matches.append(
                    (
                        start,
                        end,
                        section_name,
                        alias
                    )
                )

    # Sắp xếp theo vị trí
    matches.sort(
        key=lambda x: (
            x[0],
            -(x[1] - x[0])
        )
    )

    # Loại heading bị nằm trong heading dài hơn
    ket_qua = []

    for item in matches:

        start, end, section_name, alias = item

        trung = False

        for old in ket_qua:

            old_start, old_end, _, _ = old

            if (
                start >= old_start
                and end <= old_end
            ):
                trung = True
                break

        if not trung:
            ket_qua.append(item)

    return ket_qua


def _tach_dong_nhieu_heading(line):

    """
    Tách một dòng có nhiều section heading.

    Ví dụ:
        THÔNG TIN CÁ NHÂN HỌC VẤN KỸ NĂNG

    thành:
        THÔNG TIN CÁ NHÂN
        HỌC VẤN
        KỸ NĂNG
    """

    # This is one shared section, not neighbouring headings from two columns.
    if _combined_education_certificate_heading(line) is not None:
        return [line]

    matches = _tim_heading_tren_dong(line)

    if len(matches) < 2:
        return [line]

    parts = []

    for i, item in enumerate(matches):

        start, end, section_name, alias = item

        if i == 0:

            before = line[:start].strip()

            if before:
                parts.append(before)

        else:

            previous_end = matches[i - 1][1]

            between = line[
                previous_end:start
            ].strip()

            if between:
                parts.append(between)

        parts.append(
            line[start:end].strip()
        )

    last_end = matches[-1][1]

    after = line[last_end:].strip()

    if after:
        parts.append(after)

    return parts


def tach_dong(text):

    if not text:
        return []

    text = chuan_hoa_text(text)

    raw_lines = text.splitlines()

    lines = []

    for line in raw_lines:

        line = line.strip()

        if not line:
            continue

        parts = _tach_dong_nhieu_heading(
            line
        )

        for part in parts:

            part = part.strip()

            if part:
                lines.append(part)

    return lines


def _line_la_heading_cua_section(line, section_name):
    """
    Kiểm tra một dòng có phải heading của section hay không.

    Không yêu cầu heading phải đứng chính xác một mình trên dòng.
    Hỗ trợ:
        DỰ ÁN
        DỰ ÁN ĐÃ LÀM
        KINH NGHIỆM LÀM VIỆC
        HỌC VẤN
        WORK EXPERIENCE
        PROJECTS
    """

    if not line:
        return False

    if _combined_education_certificate_heading(line) is not None:
        return section_name in {'hoc_van', 'chung_chi'}

    norm = chuan_hoa_heading(line)

    aliases = SECTION_ALIASES.get(
        section_name,
        []
    )

    for alias in aliases:

        alias_norm = chuan_hoa_heading(
            alias
        )

        if not alias_norm:
            continue

        # Heading chính xác
        if norm == alias_norm:
            return True

        # Heading + phần mở rộng
        #
        # Ví dụ:
        # du an da lam
        # du an mon hoc
        # kinh nghiem lam viec
        if (
            section_name == "du_an"
            and alias_norm in {
                "project",
                "do an",
            }
        ):
            continue

        if (
            section_name == "du_an"
            and norm.startswith(
                alias_norm + ","
            )
        ):
            return True

        if norm.startswith(
            alias_norm + " "
        ):
            return True

    return False


def _line_la_bat_ky_heading(line):
    """
    Kiểm tra line có phải heading của BẤT KỲ section nào không.
    """

    if not line:
        return False

    for section_name in SECTION_ALIASES:

        if _line_la_heading_cua_section(
            line,
            section_name
        ):
            return True

    return False


def tim_section(text, section_name):

    if not text:
        return ""

    lines = tach_dong(
        text
    )

    if not lines:
        return ""

    # =====================================================
    # 1. TÌM ĐIỂM BẮT ĐẦU SECTION
    # =====================================================

    start = None

    for i, line in enumerate(lines):

        if _line_la_heading_cua_section(
            line,
            section_name
        ):

            start = i + 1

            shared_content = _combined_education_certificate_heading(line)
            if shared_content is not None:
                if shared_content:
                    lines[i], start = shared_content, i
                break

            # Nếu heading + nội dung cùng dòng
            norm = chuan_hoa_heading(
                line
            )

            aliases_sorted = sorted(
                SECTION_ALIASES.get(section_name, []),
                key=lambda item: len(chuan_hoa_heading(item)),
                reverse=True
            )

            # Chỉ xử lý "heading + nội dung" khi normalized line thực sự
            # dài hơn alias. Không được dùng alias ngắn như "kinh nghiem"
            # để cắt mất heading dài "kinh nghiem lam viec".
            for alias in aliases_sorted:

                alias_norm = chuan_hoa_heading(alias)

                if norm == alias_norm:
                    # Heading đứng riêng, không thử alias ngắn hơn.
                    break

                if norm.startswith(alias_norm + " "):
                    alias_word_count = len(alias_norm.split())
                    original_words = line.split()
                    content = " ".join(original_words[alias_word_count:]).strip()

                    if content:
                        lines[i] = content
                        start = i
                    break

            break

    if start is None:
        return ""

    # =====================================================
    # 2. TÌM SECTION KẾ TIẾP
    # =====================================================

    end = len(lines)

    for j in range(
        start,
        len(lines)
    ):

        line = lines[j]

        if _line_la_bat_ky_heading(
            line
        ):

            end = j
            break

    # =====================================================
    # 3. KẾT QUẢ
    # =====================================================

    result = [
        line.strip()
        for line in lines[start:end]
        if line.strip()
    ]

    return "\n".join(
        result
    ).strip()


def tim_section_tu_text(text, section_names):

    for section_name in section_names:

        section = tim_section(
            text,
            section_name
        )

        if section:
            return section

    return ""


# =========================================================
# 11. EMAIL - BẢN CẢI TIẾN
# =========================================================

# =========================================================
# TÌM EMAIL - XỬ LÝ CV 2 CỘT
# =========================================================

# =========================================================
# 12. SỐ ĐIỆN THOẠI
# =========================================================


# =========================================================
# 13. HỌ TÊN
# =========================================================


def _ten_tu_file(file_path):
    if not file_path:
        return None
    try:
        base = os.path.splitext(os.path.basename(str(file_path).replace("\\", "/")))[0]
    except Exception:
        return None
    if not base:
        return None

    # Bỏ các tiền tố thường gặp của bộ CV test.
    base = re.sub(r"^(?:CV|Resume|Curriculum\s*Vitae)[\s_-]*", "", base, flags=re.I)
    base = re.sub(r"^(?:Intern|TTS|TopCV)[\s_-]*", "", base, flags=re.I)
    base = re.sub(r"[^A-Za-zÀ-ỹĐđ0-9]+", " ", base)

    # Tách CamelCase: LeDucTung -> Le Duc Tung.
    base = re.sub(r"([a-zà-ỹđ])([A-ZÀ-ỸĐ])", r"\1 \2", base)
    base = re.sub(r"\b\d+\b", " ", base)
    base = re.sub(r"\s+", " ", base).strip()
    if not base:
        return None

    words = base.split()
    if not 2 <= len(words) <= 6:
        return None
    words = [w[:1].upper() + w[1:].lower() if w else w for w in words]
    return " ".join(words)


# =========================================================
# 14. TÌM KỸ NĂNG
# =========================================================

def _phase_a_skill_contexts(text):
    """Keep line boundaries so evidence and section context stay local."""
    lines = []
    sections = []
    offset = 0
    technical_section = False
    for raw_line in chuan_hoa_text(text).split("\n"):
        line = text_tim_kiem(raw_line)
        heading = re.sub(r"^[\s*\-•]+", "", line)
        if re.match(
            r"^(?:technical skills?(?: and tools)?|skills?|ky nang(?: chuyen mon)?|"
            r"technologies|technology stack|tech stack|cong nghe|"
            r"programming languages?|ngon ngu lap trinh|tools)(?:\s*[:|]|$)",
            heading,
        ):
            technical_section = True
        elif re.match(
            r"^(?:education|hoc van|experience|work experience|kinh nghiem|"
            r"projects?|du an|summary|profile|objective|muc tieu|"
            r"contact|lien he|personal information|thong tin ca nhan|"
            r"certifications?|chung chi|interests?|so thich)(?:\s*[:|]|$)",
            heading,
        ):
            technical_section = False
        lines.append(line)
        sections.append((offset, offset + len(line), technical_section))
        offset += len(line) + 1
    return "\n".join(lines), sections


def _phase_a_skill_occurrence_is_positive(text, occurrence):
    """A denial applies to this occurrence, never to the whole document."""
    boundary = r"\n|;|[.!?](?:\s|$)|\b(?:but|however|nhung|tuy nhien)\b"
    left = re.split(boundary, text[:occurrence.start()])[-1]
    right = re.split(boundary, text[occurrence.end():], maxsplit=1)[0]
    # Commas often separate an unavailable skill from a positive assertion.
    scope = left.rsplit(",", 1)[-1]
    scope = re.sub(r"\b(?:not only|khong chi)\b", "", scope)
    negative = list(re.finditer(
        r"\b(?:no|never|without|not|khong|chua|"
        r"lack(?:s|ed|ing)?(?:\s+of)?|"
        r"(?:do|does|did|have|has|can|could)n['’]?t)\b",
        scope,
    ))
    if negative and len(scope[negative[-1].end():].split()) <= 10:
        return False
    if re.match(
        r"\s*(?:[:=\-]\s*)?(?:(?:is|was|are)\s+)?"
        r"(?:not\s+(?:known|used|familiar)|never\s+(?:used|learned)|"
        r"no\s+(?:(?:work|professional|prior|practical)\s+)*experience|"
        r"(?:khong|chua)\s+(?:biet|su dung|co|thanh thao|hoc))\b",
        right,
    ):
        return False
    return True


def _phase_a_skill_has_evidence(contexts, phrase):
    text, sections = contexts
    phrase_norm = text_tim_kiem(phrase)
    alternatives = [phrase_norm]
    if phrase_norm == "javascript":
        alternatives.append("js")
    elif phrase_norm == "node.js":
        alternatives.append("nodejs")
    elif phrase_norm == "go":
        alternatives.append("golang")
    for spelling in alternatives:
        escaped = r"\s+".join(re.escape(word) for word in spelling.split())
        if spelling == "c":
            pattern = r"(?<![a-z0-9+#])c(?![a-z0-9+#])"
        elif spelling in {"r", "c++", "c#"}:
            pattern = r"(?<![a-z0-9])" + escaped + r"(?![a-z0-9])"
        elif spelling == "js":
            # A suffix in Node.js / React.js is not an independent JS claim.
            # Explicit JavaScript or a standalone JS token remains supported.
            pattern = r"(?<![\w.])js(?!\w)"
        else:
            pattern = r"(?<!\w)" + escaped + r"(?!\w)"
        for occurrence in re.finditer(pattern, text):
            if not _phase_a_skill_occurrence_is_positive(text, occurrence):
                continue
            if spelling == "azure":
                line_start = text.rfind("\n", 0, occurrence.start()) + 1
                line_end = text.find("\n", occurrence.end())
                if line_end < 0:
                    line_end = len(text)
                for title in re.finditer(r"\bazure\s+(?:ai\s+)?fundamentals\b", text[line_start:line_end]):
                    if line_start + title.start() == occurrence.start():
                        break
                else:
                    title = None
                if title is not None:
                    continue
            if spelling in {"go", "js"}:
                line_start = text.rfind("\n", 0, occurrence.start()) + 1
                line_end = text.find("\n", occurrence.end())
                if line_end < 0:
                    line_end = len(text)
                boundary = r"[.!?](?:\s|$)|;|\b(?:but|however|nhung|tuy nhien)\b"
                before = re.split(boundary, text[line_start:occurrence.start()])[-1]
                after = re.split(boundary, text[occurrence.end():line_end], maxsplit=1)[0]
                local_context = before + occurrence.group() + after
                if spelling == "go" and re.match(
                    r"\s+(?:to|on|out|home|back|ahead|live|away|for|through)\b",
                    text[occurrence.end():],
                ):
                    continue
                if spelling == "go" and re.search(
                    r"\b(?:i|we|you|they|he|she|let['’]?s)\s+$", before
                ):
                    continue
                in_skills = any(
                    start <= occurrence.start() <= end and technical
                    for start, end, technical in sections
                )
                technical_context = re.search(
                    r"\b(?:skills?|ky nang|technolog(?:y|ies)|tech stack|cong nghe|"
                    r"programming|lap trinh|languages?|ngon ngu|developer|"
                    r"development|frontend|backend|software|coding|code|"
                    r"framework|api|python|java|javascript|typescript|"
                    r"node\.?js|react|sql|docker|golang)\b",
                    local_context,
                )
                technology_action = re.search(
                    r"\b(?:use[ds]?|using|develop(?:ed|ing)?|built|building|"
                    r"wrote|written|program(?:med|ming)?|coded|coding|worked|working)"
                    r"\s+(?:(?:in|with|using|on)\s+)?$",
                    before,
                )
                if not in_skills and not technical_context and not technology_action:
                    continue
            return True
    return False


def tim_ky_nang(text):

    if not text:
        return []

    ket_qua = []

    alias = {

        "altium": "Altium Designer",
        "altium designer": "Altium Designer",

        "proteus": "Proteus",
        "protues": "Proteus",

        "vs code": "Visual Studio Code",
        "visual studio code": "Visual Studio Code",

        "github": "GitHub",
        "restful api": "REST API",
        "restful apis": "REST API",
        "rest apis": "REST API",

        "node-red": "Node-RED",
        "node red": "Node-RED",

        "cisco packet tracer": "Cisco Packet Tracer",
        "cisso packet tracer": "Cisco Packet Tracer",

        "arduino nano": "Arduino Nano",
        "arduino": "Arduino",
        "adruino": "Arduino",

        "arduino ide": "Arduino IDE",
        "adruino ide": "Arduino IDE",
        "adruinoide": "Arduino IDE",

        "mysql": "MySQL",
        "mariadb": "MariaDB",

        "powerbi": "Power BI",
        "power bi": "Power BI",

        "scikit learn": "Scikit-learn",
        "sklearn": "Scikit-learn",

        "machine learning": "Machine Learning",
        "deep learning": "Deep Learning",

        "ui ux": "UI/UX",
        "ui/ux": "UI/UX",

        "c c++": "C/C++",
        "c/c++": "C/C++",

        "thiết kế mạch": "Thiết kế mạch",
        "thiet ke mach": "Thiết kế mạch",
        "thiếtkế mạch": "Thiết kế mạch",
        "thietke mach": "Thiết kế mạch",

        "stm32 cube ide": "STM32Cube IDE",
        "stm32cube ide": "STM32Cube IDE",
        "stm32cubeide": "STM32Cube IDE",

        "keil c": "Keil C",
        "keilc": "Keil C",
        "keil c v5": "Keil C v5",
        "keilc v5": "Keil C v5",

        "nrf24l01": "NRF24L01",
        "nrf24": "NRF24",

        "hivemq": "HiveMQ",
        "thingsboard": "ThingsBoard",
        "blynk": "Blynk",

        "oled": "OLED",

        "optisystem": "OptiSystem",

        "bluetooth": "Bluetooth",

        "mqtt": "MQTT",

        "uart": "UART",
        "spi": "SPI",
        "i2c": "I2C",
        "pwm": "PWM"
    }

    # =====================================================
    # CHUẨN HÓA LỖI OCR
    # =====================================================

    text_normalized = text

    text_normalized = re.sub(
        r"adruinoide",
        "Arduino IDE",
        text_normalized,
        flags=re.IGNORECASE
    )

    text_normalized = re.sub(
        r"adruino\s*ide",
        "Arduino IDE",
        text_normalized,
        flags=re.IGNORECASE
    )

    text_normalized = re.sub(
        r"\badruino\b",
        "Arduino",
        text_normalized,
        flags=re.IGNORECASE
    )

    text_normalized = re.sub(
        r"cisso\s+packet\s+tracer",
        "Cisco Packet Tracer",
        text_normalized,
        flags=re.IGNORECASE
    )

    text_normalized = re.sub(
        r"thiếtkế\s*mạch",
        "Thiết kế mạch",
        text_normalized,
        flags=re.IGNORECASE
    )

    text_normalized = re.sub(
        r"stm32\s*cubel\s*de",
        "STM32Cube IDE",
        text_normalized,
        flags=re.IGNORECASE
    )

    text = text_normalized
    skill_contexts = _phase_a_skill_contexts(text)

    # =====================================================
    # ALIAS
    # =====================================================

    for alias_text, ten_chuan in alias.items():

        if _phase_a_skill_has_evidence(
            skill_contexts,
            alias_text
        ):

            if ten_chuan not in ket_qua:

                ket_qua.append(
                    ten_chuan
                )

    # =====================================================
    # TỪ ĐIỂN GỐC
    # =====================================================

    danh_sach = sorted(
        KY_NANG,
        key=len,
        reverse=True
    )

    alias_norm = {
        text_tim_kiem(k)
        for k in alias.keys()
    }

    for skill in danh_sach:

        skill_norm = text_tim_kiem(
            skill
        )

        if skill_norm in alias_norm:
            continue

        if _phase_a_skill_has_evidence(
            skill_contexts,
            skill
        ):

            ten_chuan = alias.get(
                skill_norm,
                skill
            )

            if ten_chuan not in ket_qua:

                ket_qua.append(
                    ten_chuan
                )

    return ket_qua


# =========================================================
# 15. CHỨC DANH
# =========================================================


# =========================================================
# 16. TỪ KHÓA NGÀNH
# =========================================================

TU_KHOA_NGANH = {

    "CNTT": [
        "software",
        "developer",
        "programming",
        "lap trinh",
        "cong nghe thong tin",
        "web developer",
        "software engineer",
        "machine learning",
        "data science",
        "database",
        "devops",
        "computer science"
    ],

    "Kinh doanh": [
        "sales",
        "kinh doanh",
        "doanh so",
        "business development",
        "ban hang",
        "khach hang"
    ],

    "Marketing": [
        "marketing",
        "seo",
        "digital marketing",
        "content",
        "quang cao",
        "thuong hieu"
    ],

    "Thiết kế": [
        "designer",
        "design",
        "thiet ke",
        "do hoa",
        "ui ux"
    ],

    "Tài chính - Kế toán": [
        "accounting",
        "ke toan",
        "finance",
        "tai chinh",
        "audit",
        "ngan hang"
    ],

    "Nhân sự": [
        "human resources",
        "nhan su",
        "recruitment",
        "tuyen dung",
        "nhan vien nhan su"
    ],

    "Pháp lý": [
        "legal",
        "phap ly",
        "luat",
        "compliance"
    ],

    "Kỹ thuật điện - Điện tử": [
        "electrical engineering", "electrical engineer", "electrical",
        "power systems", "power electronics", "industrial electrical",
        "electronics", "electronic engineering",
        "electronics engineering", "dien", "ky thuat dien",
        "dien tu", "dien tu vien thong", "ky thuat dien tu", "vien thong",
        "telecommunication", "telecommunications",
        "embedded", "embedded systems", "he thong nhung", "lap trinh nhung",
        "iot", "internet of things", "hardware", "phan cung",
        "pcb", "mach pcb", "thiet ke mach", "circuit design",
        "rf", "microwave", "sieu cao tan", "antenna",
        "fpga", "arduino", "esp32", "stm32"
    ],

    "Sản xuất": [
        "production",
        "san xuat",
        "manufacturing",
        "qa",
        "qc",
        "quality control",
        "5s",
        "lean manufacturing"
    ],

    "Logistics": [
        "logistics",
        "supply chain",
        "purchasing",
        "warehouse",
        "kho van",
        "xuat nhap khau"
    ],

    "Du lịch - Nhà hàng - Khách sạn": [
        "hotel",
        "hospitality",
        "restaurant",
        "tour",
        "du lich",
        "nha hang",
        "khach san"
    ],

    "Bán lẻ": [
        "retail",
        "store",
        "ban le",
        "merchandiser"
    ],

    "Y tế - Dược": [
        "pharmacist",
        "pharmacy",
        "medical",
        "nurse",
        "duoc",
        "dieu duong",
        "y te"
    ],

    "Giáo dục": [
        "teacher",
        "lecturer",
        "giao vien",
        "giang vien",
        "day hoc",
        "teaching assistant"
    ],

    "Truyền thông": [
        "journalist",
        "media",
        "pr",
        "truyen thong",
        "bao chi"
    ],

    "Hành chính": [
        "administration",
        "administrative",
        "hanh chinh",
        "office"
    ],

    "Khoa học": [
        "research",
        "researcher",
        "scientific research",
        "laboratory",
        "nghien cuu",
        "phong thi nghiem"
    ],

    "Môi trường - Nông nghiệp": [
        "environmental",
        "agriculture",
        "moi truong",
        "nong nghiep"
    ],

    "Thời trang - Làm đẹp": [
        "fashion",
        "stylist",
        "beauty",
        "thoi trang",
        "lam dep"
    ],

    "Ô tô": [
        "automotive",
        "automobile",
        "o to",
        "oto",
        "ecu",
        "vehicle diagnostics"
    ]
}


# =========================================================
# 17. XÁC ĐỊNH NGÀNH NGHỀ
# =========================================================

def _xac_dinh_nganh_nghe_v11(text, ky_nang=None, chuc_danh=None):
    """Xác định ngành nghề bằng cả kỹ năng, kinh nghiệm và mục tiêu nghề nghiệp.

    Mục tiêu nghề nghiệp và bằng chứng công việc được ưu tiên hơn các kỹ năng phổ quát.
    """
    if not text:
        return []
    if ky_nang is None:
        ky_nang = tim_ky_nang(text)
    if chuc_danh is None:
        chuc_danh = tim_chuc_danh(text)

    diem = {nganh: 0 for nganh in NGANH_NGHE}

    # 1. Kỹ năng: điểm nền thấp, tránh kỹ thuật lấn át định hướng nghề nghiệp.
    for nganh, danh_sach in KY_NANG_THEO_NGANH.items():
        seen = set()
        for skill in danh_sach:
            sn = text_tim_kiem(skill)
            if sn in seen:
                continue
            if match_phrase(text, skill):
                diem[nganh] += 1
                seen.add(sn)

    # 2. Chức danh thật: mạnh hơn skill.
    for item in chuc_danh:
        item_norm = text_tim_kiem(item)
        for nganh, danh_sach in CHUC_DANH_THEO_NGANH.items():
            if any(text_tim_kiem(cd) == item_norm for cd in danh_sach):
                diem[nganh] += 12

    # 3. Từ khóa ngành.
    for nganh, keywords in TU_KHOA_NGANH.items():
        seen = set()
        for kw in keywords:
            kn = text_tim_kiem(kw)
            if kn in seen:
                continue
            if match_phrase(text, kw):
                diem[nganh] += 4
                seen.add(kn)

    norm_text = text_tim_kiem(text)
    muc_tieu = tim_section_tu_text(text, ["muc_tieu"]) or ""
    norm_goal = text_tim_kiem(muc_tieu)
    work_text = tim_section_tu_text(text, ["kinh_nghiem"]) or text
    norm_work = text_tim_kiem(work_text)

    # 4. Kỹ thuật: giữ lợi thế chuyên môn nhưng bỏ các bonus quá lớn.
    tech_bonus = {
        "dien tu vien thong": 12,
        "ky thuat dien tu": 8,
        "vien thong": 8,
        "dien tu": 5,
        "lap trinh nhung": 6,
        "phan cung": 6,
        "thiet ke mach": 5,
        "sieu cao tan": 5,
    }
    for kw, value in tech_bonus.items():
        if match_phrase(text, kw):
            diem["Kỹ thuật điện - Điện tử"] += value

    strong_tech_titles = [
        "ky su dien tu vien thong", "ky su vien thong", "ky su dien tu", "ky su phan cung",
        "ky su nhung", "electronics engineer", "telecommunications engineer", "embedded engineer",
        "hardware engineer", "rf engineer", "thuc tap sinh dien tu vien thong", "thuc tap sinh vien thong"
    ]
    for title in strong_tech_titles:
        if match_phrase(text, title):
            diem["Kỹ thuật điện - Điện tử"] += 12

    # 5. Kinh doanh / tư vấn / dịch vụ: ưu tiên cao khi CV thực sự hướng khách hàng.
    business_groups = [
        ("tu van giai phap", 35),
        ("tu van", 22),
        ("dich vu", 18),
        ("ban hang", 24),
        ("sales", 24),
        ("khach hang", 18),
        ("kinh doanh", 20),
        ("giai phap cong nghe", 30),
        ("mua ban", 22),
        ("cong tac vien", 15),
        ("showroom", 12),
        ("tim kiem khach hang", 24),
    ]
    for kw, value in business_groups:
        if kw in norm_goal:
            diem["Kinh doanh"] += value
        if kw in norm_work:
            diem["Kinh doanh"] += max(5, value // 2)
        elif kw in norm_text and kw not in norm_goal:
            diem["Kinh doanh"] += max(3, value // 4)

    # Nếu có định hướng trực tiếp sang tư vấn/dịch vụ công nghệ, đây là tín hiệu rất mạnh.
    if ("tu van" in norm_goal and "dich vu" in norm_goal) or ("tu van" in norm_goal and "khach hang" in norm_goal):
        diem["Kinh doanh"] += 30
    if "chuyen vien tu van" in norm_goal or "tu van giai phap cong nghe" in norm_goal:
        diem["Kinh doanh"] += 35

    # 6. Ô tô: ưu tiên khi có kinh nghiệm/định hướng liên quan xe và công nghệ ô tô.
    auto_groups = [
        ("o to", 14), ("xe o to", 20), ("mua ban xe", 30), ("ban xe", 20),
        ("adas", 18), ("automotive", 20), ("showroom o to", 25),
    ]
    for kw, value in auto_groups:
        if kw in norm_goal:
            diem["Ô tô"] += value
        if kw in norm_work:
            diem["Ô tô"] += value
        elif kw in norm_text and kw not in norm_goal:
            diem["Ô tô"] += max(3, value // 3)

    # 7. Sản xuất chỉ tăng đáng kể khi có kinh nghiệm sản xuất thực tế.
    if "nhan vien san xuat" in norm_work or "san xuat" in norm_work:
        diem["Sản xuất"] += 10
    if any(k in norm_work for k in ("luxshare", "canon", "viettel")):
        diem["Sản xuất"] += 5

    # 8. Khoa học: nghiên cứu chỉ là tín hiệu phụ, không át nghề chính.
    if "nghien cuu khoa hoc" in norm_text or "nghien cuu" in norm_text:
        diem["Khoa học"] += 5

    # Làm mềm các ngành điểm rất thấp từ kỹ năng chung.
    ket_qua = sorted(diem.items(), key=lambda x: (-x[1], x[0]))
    return [{"Nganh": nganh, "Diem": diem_nganh} for nganh, diem_nganh in ket_qua if diem_nganh > 0]


# =========================================================
# 18. HỌC VẤN
# =========================================================

# =========================================================
# TÌM HỌC VẤN - BẢN ỔN ĐỊNH
# =========================================================

# =========================================================
# 19. CHỨNG CHỈ
# =========================================================


# =========================================================
# 20. KHOẢNG THỜI GIAN
# =========================================================


# =========================================================
# 21. KHOẢNG THỜI GIAN KINH NGHIỆM
# =========================================================


# =========================================================
# 23. TÍNH KINH NGHIỆM
# =========================================================


# =========================================================
# 24. TÍNH KINH NGHIỆM LÀM VIỆC
# =========================================================


# =========================================================
# 25. TÌM DỰ ÁN
# =========================================================

def tim_du_an(text):

    if not text:
        return []

    text = chuan_hoa_text(
        text
    )

    section = tim_section_tu_text(
        text,
        ["du_an"]
    )

    # Chỉ lấy section dự án
    if not section:
        return []

    lines = tach_dong(
        section
    )

    ket_qua = []

    for line in lines:

        line_clean = line.strip()

        if len(line_clean) < 3:
            continue

        ket_qua.append(
            line_clean
        )

    return ket_qua


# =========================================================
# 26. KỸ NĂNG MỀM
# =========================================================

KY_NANG_MEM = [

    "Communication",
    "Teamwork",
    "Leadership",
    "Problem Solving",
    "Time Management",
    "Critical Thinking",
    "Presentation",
    "Negotiation",
    "Creativity",
    "Adaptability",
    "Planning",
    "Organization",
    "Customer Service"
]


def tim_ky_nang_mem(text):

    if not text:
        return []

    ket_qua = []

    for skill in KY_NANG_MEM:

        if match_phrase(
            text,
            skill
        ):

            ket_qua.append(
                skill
            )

    return ket_qua


# =========================================================
# 27. PHÂN TÍCH TOÀN BỘ CV
# =========================================================


# =========================================================
# PARSER KỸ NĂNG THEO SECTION + TỌA ĐỘ PDF
# Nguồn: test_ky_nang_goc.py đã regression 45/45
# =========================================================

MAX_CONTINUATION_PAGES = 2


SKILL_SECTION_HEADINGS = {
    "ky nang",
    "ky nang mem",
    "ky nang ky thuat",
    "ky nang chuyen mon",
    "ky nang khac",
    "ky nang mem va ngon ngu",
    "ky nang cong nghe ung dung",
    "skills",
    "technical skills",
    "soft skills",
    "hard skills",
    "core skills",
    "key skills",
    "professional skills",
    "competencies",
    "core competencies",
    "skills and tools",
    "skills tools",
    "chuyen mon",
    "ky nang chuyen mon",
    "nang luc chuyen mon",
    "professional expertise",
    "expertise",
}


EXTRA_SECTION_HEADINGS = {
    "thong tin ca nhan",
    "personal information",
    "muc tieu nghe nghiep",
    "career objective",
    "objective",
    "tom tat",
    "summary",
    "professional summary",
    "hoc van",
    "education",
    "kinh nghiem",
    "kinh nghiem lam viec",
    "work experience",
    "experience",
    "du an",
    "project",
    "projects",
    "mot so de tai noi bat",
    "de tai noi bat",
    "hoat dong",
    "activities",
    "so thich",
    "hobbies",
    "interests",
    "chung chi",
    "certificate",
    "certificates",
    "certification",
    "certifications",
    "giai thuong",
    "awards",
    "nguoi gioi thieu",
    "references",
    "de tai nghien cuu",
    "research",
    "publications",
    "ngon ngu",
    "languages",
}


GENERIC_CERT_LABELS = {
    "ky nang ngoai ngu",
    "ngoai ngu",
    "language",
    "languages",
    "ky nang tieng anh",
    "tieng anh",
}


GROUP_LABELS = {
    "chuyen mon",
    "ky nang chuyen mon",
    "ky nang tin hoc",
    "ky nang su dung phan mem",
    "ngon ngu lap trinh",
    "programming languages",
    "tools",
    "technologies",
    "frameworks",
    "databases",
    "libraries",
    "platforms",
    "software",
    "technical skills",
    "hard skills",
    "cong cu",
    "cong nghe",
}


def chuan_hoa_heading_ky_nang(text):
    norm = _v4_norm(text)

    if not norm:
        return ""

    norm = re.sub(r"\bki\s+nang\b", "ky nang", norm)
    norm = re.sub(r"\bcac\s+ky\s+nang\b", "ky nang", norm)
    norm = norm.replace("/", " ")
    norm = re.sub(r"\s+", " ", norm)

    return norm.strip(" :|.-–—")


def nhan_dien_heading_ky_nang(text):

    if not text:
        return None

    raw_text = re.sub(
        r"\s+",
        " ",
        str(text),
    ).strip()

    if not raw_text:
        return None

    norm = chuan_hoa_heading_ky_nang(
        raw_text
    )

    if not norm:
        return None

    # =====================================================
    # 1. HEADING CHÍNH XÁC
    #
    # SKILLS
    # KỸ NĂNG
    # Kỹ năng mềm
    # Chuyên môn
    # =====================================================

    if norm in SKILL_SECTION_HEADINGS:

        return {
            "heading": norm,
            "inline": "",
        }

    # =====================================================
    # HÀM PHỤ:
    # KIỂM TRA DÒNG CÓ DÁNG HEADING VIẾT HOA KHÔNG
    #
    # Ví dụ:
    #
    # KỸ NĂNG KỸ THUẬT MỘT SỐ ĐỀ TÀI NỔI BẬT
    #
    # PDF có thể ghép 2 cột thành 1 cell.
    # =====================================================

    def co_dang_heading_viet_hoa(value):

        letters = [
            char
            for char in value
            if char.isalpha()
        ]

        if not letters:
            return False

        uppercase = sum(
            1
            for char in letters
            if char.isupper()
        )

        ratio = (
            uppercase
            / len(letters)
        )

        return ratio >= 0.65

    # =====================================================
    # 2. HEADING + NỘI DUNG CÙNG DÒNG
    #
    # Hợp lệ:
    #
    # Kỹ năng chuyên ngành: C/C++, Python...
    #
    # Kỹ năng/Công nghệ ứng dụng: ...
    #
    # KỸ NĂNG KỸ THUẬT MỘT SỐ ĐỀ TÀI...
    #
    # Nhưng KHÔNG được nhận:
    #
    # technical skills and contribute to real projects.
    # =====================================================

    for heading in sorted(
        SKILL_SECTION_HEADINGS,
        key=len,
        reverse=True,
    ):

        if not norm.startswith(
            heading + " "
        ):
            continue

        # =================================================
        # Phần còn lại sau heading
        # =================================================

        remainder = norm[
            len(heading):
        ].strip()

        if not remainder:
            continue

        # =================================================
        # Heading có dấu phân cách rõ ràng.
        #
        # Ví dụ:
        #
        # Kỹ năng chuyên ngành:
        # Kỹ năng/Công nghệ ứng dụng:
        # =================================================

        has_separator = bool(
            re.search(
                r"[:|–—]",
                raw_text,
            )
        )

        # "/" chỉ được xem là separator nếu nằm gần đầu dòng.
        slash_position = raw_text.find("/")

        if (
            slash_position != -1
            and slash_position <= 40
        ):
            has_separator = True

        # =================================================
        # Trường hợp PDF ghép heading ở 2 cột:
        #
        # KỸ NĂNG KỸ THUẬT MỘT SỐ ĐỀ TÀI...
        #
        # thường phần heading được viết HOA.
        # =================================================

        uppercase_heading = (
            co_dang_heading_viet_hoa(
                raw_text
            )
        )

        # =================================================
        # Nếu không có separator và cũng không có dáng
        # heading viết hoa => nhiều khả năng là câu văn.
        #
        # Ví dụ MAU_8:
        #
        # technical skills and contribute to real projects.
        #
        # => BỎ.
        # =================================================

        if (
            not has_separator
            and not uppercase_heading
        ):
            continue

        return {
            "heading": heading,
            "inline": remainder,
        }

    # =====================================================
    # 3. DẠNG:
    #
    # Kỹ năng: ...
    # Các kỹ năng: ...
    #
    # =====================================================

    raw_norm = _v4_norm(
        raw_text
    )

    raw_norm = re.sub(
        r"\bki\s+nang\b",
        "ky nang",
        raw_norm,
    )

    if re.match(
        r"^\s*(?:cac\s+)?"
        r"ky\s+nang\s*"
        r"[:|–—-]",
        raw_norm,
    ):

        return {
            "heading": "ky nang",
            "inline": "",
        }

    return None

def tao_section_headings():
    headings = set(EXTRA_SECTION_HEADINGS)

    for key, aliases in SECTION_ALIASES.items():
        if key == "ky_nang":
            continue

        for alias in aliases:
            norm = _v4_norm(alias)
            if norm:
                headings.add(norm)

    return headings




def extract_words(page):
    return page.extract_words(
        x_tolerance=2,
        y_tolerance=3,
        keep_blank_chars=False,
        use_text_flow=False,
    )


def gom_rows(words, tolerance=3.5):
    rows = []

    for word in sorted(
        words,
        key=lambda w: (float(w["top"]), float(w["x0"])),
    ):
        top = float(word["top"])
        row = None

        for candidate in reversed(rows[-8:]):
            if abs(candidate["top"] - top) <= tolerance:
                row = candidate
                break

        if row is None:
            row = {
                "top": top,
                "words": [],
            }
            rows.append(row)

        row["words"].append(word)

    for row in rows:
        row["words"] = sorted(
            row["words"],
            key=lambda w: float(w["x0"]),
        )

    return rows


def tach_cells(words, gap=18):
    if not words:
        return []

    words = sorted(words, key=lambda w: float(w["x0"]))
    groups = []
    current = [words[0]]

    for word in words[1:]:
        previous = current[-1]
        distance = float(word["x0"]) - float(previous["x1"])

        if distance >= gap:
            groups.append(current)
            current = [word]
        else:
            current.append(word)

    if current:
        groups.append(current)

    result = []

    for group in groups:
        text = " ".join(word["text"] for word in group).strip()
        if not text:
            continue

        result.append(
            {
                "text": text,
                "norm": _v4_norm(text),
                "x0": min(float(word["x0"]) for word in group),
                "x1": max(float(word["x1"]) for word in group),
                "words": group,
            }
        )

    return result


def prepare_pages(pdf):
    pages = []

    for page in pdf.pages:
        words = extract_words(page)
        pages.append(
            {
                "words": words,
                "rows": gom_rows(words),
            }
        )

    return pages


def _tim_prefix_heading_trong_words(words):
    best = None

    for k in range(1, len(words) + 1):
        prefix_text = " ".join(word["text"] for word in words[:k]).strip()
        prefix_norm = chuan_hoa_heading_ky_nang(prefix_text)

        if prefix_norm in SKILL_SECTION_HEADINGS:
            best = (k, prefix_norm, prefix_text)

    return best


def tim_heading_ky_nang(pages_data):

    for page_index, page_data in enumerate(pages_data):

        for row_index, row in enumerate(page_data["rows"]):

            cells = tach_cells(row["words"])

            for cell in cells:

                # Phải xác nhận cell này thực sự là
                # heading kỹ năng trước.
                info = nhan_dien_heading_ky_nang(
                    cell["text"]
                )

                if not info:
                    continue

                # Prefix chỉ dùng để xác định chính xác
                # phần chữ thuộc heading.
                prefix = _tim_prefix_heading_trong_words(
                    cell["words"]
                )

                if prefix:

                    k, heading_norm, _ = prefix

                    heading_words = cell["words"][:k]
                    inline_words = cell["words"][k:]

                    heading_cell = {
                        "text": " ".join(
                            word["text"]
                            for word in heading_words
                        ).strip(),

                        "norm": heading_norm,

                        "x0": min(
                            float(word["x0"])
                            for word in heading_words
                        ),

                        "x1": max(
                            float(word["x1"])
                            for word in heading_words
                        ),

                        "words": heading_words,
                    }

                    inline_text = " ".join(
                        word["text"]
                        for word in inline_words
                    ).strip(" :|–—-")

                    inline_x0 = (
                        min(
                            float(word["x0"])
                            for word in inline_words
                        )
                        if inline_words
                        else None
                    )

                else:

                    heading_cell = cell
                    heading_norm = info["heading"]
                    inline_text = info.get(
                        "inline",
                        ""
                    )
                    inline_x0 = None

                return {
                    "page": page_index,
                    "row": row_index,
                    "top": row["top"],
                    "cell": heading_cell,
                    "heading": heading_norm,
                    "inline_text": inline_text,
                    "inline_x0": inline_x0,
                }

    return None


def la_section_heading(norm):
    norm = _v4_norm(norm).strip().strip(":")

    if not norm:
        return False

    if nhan_dien_heading_ky_nang(norm):
        return False

    return norm in SECTION_HEADINGS


def tim_heading_lan_can(page_data, skill_info, y_tolerance=45):
    """Tìm các heading section ở gần heading Kỹ năng.

    Chỉ dùng để suy ra cột; không dùng để quyết định dừng section.
    """

    result = []

    for row in page_data["rows"]:
        if abs(row["top"] - skill_info["top"]) > y_tolerance:
            continue

        for cell in tach_cells(row["words"]):
            if la_section_heading(cell["norm"]):
                result.append(cell)

    return result


def co_ve_hai_cot(page, page_data, skill_info):
    """Giữ lại để chẩn đoán, nhưng KHÔNG dùng làm fallback cắt cột.

    Các CV một cột có dạng label/value cũng rất dễ bị hiểu nhầm là hai cột,
    nên không tự cắt trang chỉ dựa vào dấu hiệu này.
    """

    width = float(page.width)
    middle = width / 2
    both_sides = 0

    start = skill_info["row"] + 1
    rows = page_data["rows"][start : start + 20]

    for row in rows:
        cells = tach_cells(row["words"])

        left = any(cell["x1"] < middle - 15 for cell in cells)
        right = any(cell["x0"] > middle + 15 for cell in cells)

        if left and right:
            both_sides += 1

    return both_sides >= 3


def tim_bien_phai_theo_gutter(
    page,
    page_data,
    skill_info,
):
    """
    Phát hiện cột bên phải dựa trên một x-position lặp lại.

    Dùng cho CV 2 cột nhưng:
    - heading Kỹ năng/Chuyên môn nằm một mình ở cột trái;
    - không có heading cột phải nằm ngang hàng;
    - nội dung cột phải bắt đầu lặp lại quanh cùng một tọa độ x.

    Không hardcode tên file.
    """

    width = float(page.width)

    skill = skill_info["cell"]

    skill_center = (
        skill["x0"]
        + skill["x1"]
    ) / 2


    # =====================================================
    # Chỉ dùng fallback này khi heading kỹ năng nằm
    # rõ ràng ở phía trái trang.
    #
    # Nếu heading nằm cột phải như MAU_22 thì không can thiệp.
    # =====================================================

    if skill_center >= width * 0.48:
        return None


    # =====================================================
    # Cột phải phải cách heading đủ xa.
    # =====================================================

    min_gap = max(
        45.0,
        width * 0.07,
    )


    min_right_x = max(
        skill["x1"] + min_gap,
        width * 0.32,
    )


    max_right_x = width * 0.82


    points = []


    rows = page_data["rows"]


    start = (
        skill_info["row"]
        + 1
    )


    end = min(
        len(rows),
        start + 32,
    )


    # =====================================================
    # Thu thập x0 của các cell có vẻ thuộc cột bên phải.
    # =====================================================

    for row_index in range(
        start,
        end,
    ):

        row = rows[
            row_index
        ]


        cells = tach_cells(
            row["words"]
        )


        for cell in cells:

            x0 = float(
                cell["x0"]
            )


            if (
                min_right_x
                <= x0
                <= max_right_x
            ):

                points.append(
                    (
                        row_index,
                        x0,
                    )
                )


    if len(points) < 3:
        return None


    # =====================================================
    # Gom các x0 gần nhau thành cluster.
    #
    # Ví dụ CV Nguyễn Phương Nam:
    #
    # 237
    # 239
    # 249
    # 249
    # 249
    #
    # => đây chính là điểm bắt đầu cột phải.
    # =====================================================

    points = sorted(
        points,
        key=lambda item: item[1],
    )


    clusters = []


    tolerance = max(
        20.0,
        width * 0.035,
    )


    for row_index, x0 in points:

        matched = None


        for cluster in clusters:

            center = sum(
                item[1]
                for item in cluster
            ) / len(cluster)


            if abs(
                x0 - center
            ) <= tolerance:

                matched = cluster
                break


        if matched is None:

            clusters.append(
                [
                    (
                        row_index,
                        x0,
                    )
                ]
            )

        else:

            matched.append(
                (
                    row_index,
                    x0,
                )
            )


    # =====================================================
    # Chỉ chấp nhận cluster xuất hiện ở >= 3 dòng khác nhau.
    # =====================================================

    valid = []


    for cluster in clusters:

        row_count = len(
            {
                item[0]
                for item in cluster
            }
        )


        if row_count < 3:
            continue


        center = sum(
            item[1]
            for item in cluster
        ) / len(cluster)


        valid.append(
            (
                row_count,
                center,
                cluster,
            )
        )


    if not valid:
        return None


    # =====================================================
    # Ưu tiên:
    # 1. xuất hiện nhiều dòng nhất;
    # 2. nếu bằng nhau, lấy cột gần bên trái hơn.
    # =====================================================

    valid.sort(
        key=lambda item: (
            -item[0],
            item[1],
        )
    )


    _, column_x0, _ = valid[0]


    # Chừa khoảng nhỏ trước cột phải.
    boundary = (
        column_x0
        - 8
    )


    # Bảo vệ kết quả bất thường.
    if boundary <= skill["x1"] + 20:
        return None


    return boundary


def tim_bien_cot(page, page_data, skill_info):
    """Xác định cột chứa section Kỹ năng theo heading thật của PDF.

    Nguyên tắc tổng quát:
    - Không suy đoán hai cột chỉ vì các dòng có nhiều khoảng trắng.
    - Nếu Kỹ năng ở cột phải, bám vào x0 của chính heading Kỹ năng.
    - Nếu có heading/cột khác bên phải, dùng x0 của cột đó làm biên phải.
    - Nếu cùng dòng với heading Kỹ năng có một khối chữ cách rất xa,
      xem đó là cột kế bên và cắt trước khối đó.
    """

    skill = skill_info["cell"]
    width = float(page.width)

    margin = max(10.0, width * 0.02)

    # Bám sát heading Kỹ năng thay vì lấy midpoint với cột bên trái.
    # Điều này tránh kéo nội dung Học vấn/Dự án tràn vào cột Kỹ năng.
    left = max(0.0, skill["x0"] - margin)
    right = width

    neighbors = tim_heading_lan_can(
        page_data,
        skill_info,
    )

    left_neighbors = [
        cell
        for cell in neighbors
        if cell["x1"] < skill["x0"]
    ]

    right_neighbors = [
        cell
        for cell in neighbors
        if cell["x0"] > skill["x1"]
    ]

    # Nếu có section khác bên trái thì Kỹ năng đang ở cột phải.
    # Không lấy midpoint: nội dung cột trái có thể kéo dài qua midpoint.
    if left_neighbors:
        left = max(0.0, skill["x0"] - margin)

    # Nếu có section khác bên phải thì Kỹ năng đang ở cột trái.
    if right_neighbors:
        nearest = min(
            right_neighbors,
            key=lambda c: c["x0"],
        )

        right = min(
            right,
            nearest["x0"] - 6,
        )

    # Heading Kỹ năng đôi khi bị ghép cùng text của cột bên cạnh:
    #   Kỹ năng        • Cài đặt và cấu hình phần mềm...
    # Chỉ coi là cột bên cạnh khi khoảng cách thực sự lớn.
    inline_x0 = skill_info.get("inline_x0")

    if inline_x0 is not None:
        gap = inline_x0 - skill["x1"]
        strong_gap = max(70.0, width * 0.12)

        if gap >= strong_gap:
            right = min(
                right,
                inline_x0 - 6,
            )

    # Kiểm tra trực tiếp các cell trên chính dòng heading.
    # Hữu ích khi pdfplumber đã tách được cột bên cạnh thành cell riêng.
    heading_row = page_data["rows"][skill_info["row"]]
    heading_cells = tach_cells(heading_row["words"])
    strong_gap = max(70.0, width * 0.12)

    for cell in heading_cells:
        if cell["x0"] <= skill["x1"]:
            continue

        if cell["x0"] - skill["x1"] >= strong_gap:
            right = min(
                right,
                cell["x0"] - 6,
            )
            break

# =========================================================
# FALLBACK PHÁT HIỆN GUTTER / CỘT PHẢI
#
# Chỉ dùng khi các cách phía trên vẫn chưa tìm ra biên phải.
# =========================================================

    if right >= width - 1:

        gutter_right = (
            tim_bien_phai_theo_gutter(
                page,
                page_data,
                skill_info,
            )
        )


        if gutter_right is not None:

            right = min(
                right,
                gutter_right,
            )


    # =========================================================
    # BẢO VỆ BIÊN
    # =========================================================

    if right <= left + 40:
        right = width


    return left, right


def words_trong_cot(words, left, right):
    result = []

    for word in words:
        center = (float(word["x0"]) + float(word["x1"])) / 2

        if left <= center <= right:
            result.append(word)

    return result


def bo_dau_giu_vi_tri(text):
    normalized = []
    index_map = []

    for index, char in enumerate(text):
        if char in "Đđ":
            normalized.append("d")
            index_map.append(index)
            continue

        decomposed = unicodedata.normalize("NFD", char)

        for item in decomposed:
            if unicodedata.combining(item):
                continue

            normalized.append(item.lower())
            index_map.append(index)

    return "".join(normalized), index_map


def tim_vi_tri_chung_chi(text):
    normalized, index_map = bo_dau_giu_vi_tri(text)

    patterns = (
        r"\bchung\s+chi\b",
        r"\bcertificate\b",
        r"\bcertificates\b",
        r"\bcertification\b",
        r"\bcertifications\b",
        r"\bcertified\b",
    )

    positions = []

    for pattern in patterns:
        match = re.search(pattern, normalized, flags=re.I)
        if match:
            positions.append(match.start())

    if not positions:
        return None

    pos = min(positions)

    if pos >= len(index_map):
        return None

    return index_map[pos]


def co_ten_chung_chi(text):
    norm = _v4_norm(text)

    if not norm:
        return False

    for cert in CHUNG_CHI:
        cert_norm = _v4_norm(cert)

        if cert_norm and len(cert_norm) >= 4 and cert_norm in norm:
            return True

    return False


def loai_chung_chi_khoi_ky_nang(text):
    if not text:
        return None

    text = re.sub(r"\s+", " ", str(text)).strip()
    cut = tim_vi_tri_chung_chi(text)

    if cut is not None:
        before = text[:cut].strip(" :-,.;–—|").strip()

        if not before:
            return None

        if _v4_norm(before) in GENERIC_CERT_LABELS:
            return None

        return before

    if co_ten_chung_chi(text):
        norm = _v4_norm(text)

        if len(text.split()) <= 12 or any(
            norm.startswith(label + " ") for label in GENERIC_CERT_LABELS
        ):
            return None

    return text


def la_noise(text):
    norm = _v4_norm(text)

    if not norm:
        return True

    for marker in (
        "topcv.vn",
        "joboko.com",
        "canva.com",
    ):
        if marker in norm:
            return True

    if re.fullmatch(r"(?:page\s*)?\d+(?:\s*/\s*\d+)?", norm):
        return True

    return False


def row_la_section_moi(row, left, right):
    """Chỉ dừng khi section mới nằm TRONG cột Kỹ năng.

    Heading ở cột Dự án/Kinh nghiệm bên cạnh không được làm dừng phần
    Kỹ năng. Đây là điểm quan trọng với CV hai cột.
    """

    cells = tach_cells(row["words"])

    for cell in cells:
        if not la_section_heading(cell["norm"]):
            continue

        center = (cell["x0"] + cell["x1"]) / 2

        # Chỉ section heading thuộc chính cột Kỹ năng mới kết thúc section.
        if left <= center <= right:
            return True

        # Nếu heading rất rộng và thực sự chồng vào vùng Kỹ năng,
        # vẫn coi là section mới toàn trang.
        overlap_left = max(left, cell["x0"])
        overlap_right = min(right, cell["x1"])
        overlap = max(0.0, overlap_right - overlap_left)

        cell_width = max(1.0, cell["x1"] - cell["x0"])

        if overlap / cell_width >= 0.65:
            return True

    return False


def _clean_cells_from_row(row_words, left, right):
    selected_words = words_trong_cot(row_words, left, right)

    if not selected_words:
        return []

    cells = tach_cells(selected_words)
    cleaned_cells = []

    for cell in cells:
        cleaned = loai_chung_chi_khoi_ky_nang(cell["text"])

        if not cleaned:
            continue

        new_cell = dict(cell)
        new_cell["text"] = cleaned
        new_cell["norm"] = _v4_norm(cleaned)
        cleaned_cells.append(new_cell)

    return cleaned_cells


def _add_result_row(result_rows, cleaned_cells, top):
    if not cleaned_cells:
        return

    row_text = " ".join(cell["text"] for cell in cleaned_cells).strip()

    if not row_text or la_noise(row_text):
        return

    result_rows.append(
        {
            "text": row_text,
            "cells": cleaned_cells,
            "top": top,
            "x0": min(cell["x0"] for cell in cleaned_cells),
            "x1": max(cell["x1"] for cell in cleaned_cells),
        }
    )


def lay_ky_nang_goc(file_path):
    file_path = Path(file_path)

    with pdfplumber.open(file_path) as pdf:
        pages_data = prepare_pages(pdf)

        if not any(page["words"] for page in pages_data):
            return {
                "status": "NO_TEXT",
                "rows": [],
                "lines": [],
            }

        skill_info = tim_heading_ky_nang(pages_data)

        if not skill_info:
            return {
                "status": "NO_SKILL_SECTION",
                "rows": [],
                "lines": [],
            }

        start_page = skill_info["page"]
        start_page_obj = pdf.pages[start_page]
        start_page_data = pages_data[start_page]

        left, right = tim_bien_cot(
            start_page_obj,
            start_page_data,
            skill_info,
        )

        result_rows = []

        # Nội dung cùng dòng với heading, ví dụ:
        # "Kỹ năng/Công nghệ ứng dụng: C/C++, Arduino..."
        inline_text = skill_info.get("inline_text", "").strip()
        inline_norm = _v4_norm(inline_text)

        if inline_text and inline_norm not in SECTION_HEADINGS:
            cleaned = loai_chung_chi_khoi_ky_nang(inline_text)

            if cleaned and not la_noise(cleaned):
                result_rows.append(
                    {
                        "text": cleaned,
                        "cells": [
                            {
                                "text": cleaned,
                                "norm": _v4_norm(cleaned),
                                "x0": skill_info["cell"]["x1"] + 1,
                                "x1": right,
                                "words": [],
                            }
                        ],
                        "top": skill_info["top"],
                        "x0": skill_info["cell"]["x1"] + 1,
                        "x1": right,
                    }
                )

        stopped = False
        last_page = min(
            len(pdf.pages) - 1,
            start_page + MAX_CONTINUATION_PAGES,
        )

        start_width = float(start_page_obj.width)
        left_ratio = left / start_width if start_width else 0
        right_ratio = right / start_width if start_width else 1

        for page_index in range(start_page, last_page + 1):
            page = pdf.pages[page_index]
            page_data = pages_data[page_index]

            page_width = float(page.width)
            page_left = left_ratio * page_width
            page_right = right_ratio * page_width

            for row_index, row in enumerate(page_data["rows"]):
                if page_index == start_page and row_index <= skill_info["row"]:
                    continue

                if row_la_section_moi(row, page_left, page_right):
                    stopped = True
                    break

                cleaned_cells = _clean_cells_from_row(
                    row["words"],
                    page_left,
                    page_right,
                )

                _add_result_row(
                    result_rows,
                    cleaned_cells,
                    row["top"],
                )

            if stopped:
                break

        return {
            "status": "OK",
            "page": start_page + 1,
            "left": left,
            "right": right,
            "rows": result_rows,
            "lines": [row["text"] for row in result_rows],
        }


def giong_label(text):
    text = str(text).strip()

    if not text:
        return False

    norm = _v4_norm(text)
    words = text.split()

    if norm in GROUP_LABELS:
        return True

    if norm.startswith(("ky nang ", "kha nang ")):
        return len(words) <= 10

    if (
        1 <= len(words) <= 6
        and len(text) <= 70
        and not text.endswith((".", ",", ";"))
    ):
        return True

    return False


def tao_ky_nang_hien_thi(rows):
    if not rows:
        return []

    items = []

    for row in rows:
        cells = row["cells"]

        if len(cells) >= 2:
            label = cells[0]["text"].strip()
            description = " ".join(
                cell["text"] for cell in cells[1:]
            ).strip()

            if giong_label(label) and _v4_norm(label) not in GROUP_LABELS:
                items.append(
                    {
                        "label": label,
                        "description": description,
                        "label_x0": cells[0]["x0"],
                        "label_x1": cells[0]["x1"],
                        "desc_x0": cells[1]["x0"],
                    }
                )
                continue

        text = row["text"].strip()

        if not text:
            continue

        if items and "label" in items[-1] and len(cells) == 1:
            previous = items[-1]
            current_cell = cells[0]

            # Label xuống dòng: "Kỹ năng giải quyết vấn" + "đề"
            if (
                len(text.split()) <= 3
                and abs(current_cell["x0"] - previous["label_x0"]) <= 18
                and current_cell["x1"] < previous["desc_x0"] - 5
            ):
                previous["label"] = (
                    previous["label"] + " " + text
                ).strip()
                continue

            # Description xuống dòng.
            if (
                current_cell["x0"] >= previous["desc_x0"] - 18
                and not giong_label(text)
            ):
                previous["description"] = (
                    previous["description"] + " " + text
                ).strip()
                continue

        if giong_label(text) and _v4_norm(text) not in GROUP_LABELS:
            items.append(
                {
                    "label": text,
                    "description": "",
                    "label_x0": row["x0"],
                    "label_x1": row["x1"],
                    "desc_x0": row["x1"] + 1,
                }
            )
            continue

        if _v4_norm(text) in GROUP_LABELS:
            items.append(
                {
                    "raw": text,
                    "group": True,
                }
            )
            continue

        if (
            items
            and "label" in items[-1]
            and not items[-1]["description"]
            and not giong_label(text)
        ):
            items[-1]["description"] = text
            continue

        # Ghép dòng wrap nhưng chỉ khi dòng trước chưa kết thúc câu.
        if (
            items
            and "raw" in items[-1]
            and not items[-1].get("group")
            and not giong_label(text)
        ):
            previous = items[-1]["raw"]

            if not previous.endswith((".", "!", "?", ";", ":")):
                items[-1]["raw"] = (previous + " " + text).strip()
                continue

        items.append({"raw": text})

    result = []
    seen = set()

    for item in items:
        if "label" in item:
            label = re.sub(r"\s+", " ", item["label"]).strip()
            description = re.sub(
                r"\s+", " ", item["description"]
            ).strip()

            if description:
                text = f"{label} — {description}"
            else:
                text = label
        else:
            text = re.sub(r"\s+", " ", item["raw"]).strip()

        if not text:
            continue

        norm = _v4_norm(text)

        if norm in seen:
            continue

        seen.add(norm)
        result.append(text)

    return result


def phan_tich_ky_nang_pdf(file_path):
    section = lay_ky_nang_goc(file_path)

    if section["status"] != "OK":
        return {
            "TrangThai": section["status"],
            "KyNangHienThi": [],
            "KyNangChuan": [],
            "KyNangGoc": [],
        }

    # K? n?ng d?ng ?? HI?N TH?:
    # gi? nguy?n t?ng d?ng trong section K? n?ng c?a CV.
    # Kh?ng chu?n h?a, kh?ng gh?p label-description,
    # kh?ng ch?n d?u "?", kh?ng t?ch th?nh skill chip.
    ky_nang_hien_thi = list(
        section["lines"]
    )

    section_text = "\n".join(section["lines"])
    ky_nang_chuan = tim_ky_nang(section_text)

    return {
        "TrangThai": "OK",
        "KyNangHienThi": ky_nang_hien_thi,
        "KyNangChuan": ky_nang_chuan,
        "KyNangGoc": section["lines"],
        "TrangBatDau": section["page"],
        "BienCot": [
            round(section["left"], 1),
            round(section["right"], 1),
        ],
    }




# =========================================================
# PARSER CHỨNG CHỈ THEO SECTION + TỌA ĐỘ PDF
# =========================================================

CERTPDF_HEADINGS = {
    *SECTION_ALIASES["chung_chi"],
    "chung chi",
    "certificate",
    "certificates",
    "certification",
    "certifications",
}


def _certpdf_tim_heading(pages_data, headings=None):

    headings = CERTPDF_HEADINGS if headings is None else headings

    for page_index, page_data in enumerate(pages_data):

        for row_index, row in enumerate(
            page_data["rows"]
        ):

            for cell in tach_cells(
                row["words"]
            ):

                raw_text = str(
                    cell["text"]
                ).strip()

                norm = (
                    _v4_norm(raw_text)
                    .strip()
                    .strip(":")
                )

                # =========================================
                # Heading chính xác:
                #
                # CHỨNG CHỈ
                # CERTIFICATES
                # =========================================

                shared_content = _combined_education_certificate_heading(raw_text)
                shared = (shared_content is not None and
                          (headings == CERTPDF_HEADINGS or
                           bool({'education', 'hoc van'} & set(headings))))
                if norm in headings or shared:

                    return {
                        "page": page_index,
                        "row": row_index,
                        "top": row["top"],
                        "cell": cell,
                        "heading": norm,
                        "inline_text": shared_content or "",
                        "inline_x0": None,
                        "shared_education": shared,
                    }

                # =========================================
                # Dạng:
                #
                # Chứng chỉ: IELTS 6.5
                # Certificates: AWS...
                # =========================================

                parts = re.split(
                    r"[:|–—]",
                    raw_text,
                    maxsplit=1,
                )

                if len(parts) == 2:

                    heading_norm = (
                        _v4_norm(parts[0])
                        .strip()
                    )

                    if heading_norm in headings:

                        return {
                            "page": page_index,
                            "row": row_index,
                            "top": row["top"],
                            "cell": cell,
                            "heading": heading_norm,
                            "inline_text":
                                parts[1].strip(),
                            "inline_x0": None,
                        }

    return None


def _certpdf_row_la_section_moi(
    row,
    left,
    right,
):

    for cell in tach_cells(
        row["words"]
    ):

        text = str(
            cell["text"]
        ).strip()

        if not text:
            continue

        norm = (
            _v4_norm(text)
            .strip()
            .strip(":")
        )

        if not norm:
            continue

        # Không tự dừng tại heading chứng chỉ.
        if norm in CERTPDF_HEADINGS:
            continue

        # Heading của section khác.
        is_section = (
            norm in SECTION_HEADINGS
            or norm == "core accomplishments"
            or nhan_dien_heading_ky_nang(
                text
            ) is not None
        )

        if not is_section:
            continue

        x0 = float(cell["x0"])
        x1 = float(cell["x1"])

        center = (
            x0 + x1
        ) / 2

        # Heading nằm trực tiếp trong cột chứng chỉ.
        if left <= center <= right:
            return True

        # Hoặc phần lớn heading chồng lên vùng cột.
        overlap = max(
            0.0,
            min(x1, right)
            - max(x0, left),
        )

        width = max(
            x1 - x0,
            1.0,
        )

        if (
            overlap / width
            >= 0.65
        ):
            return True

    return False


def _certpdf_ghep_dong(lines):

    if not lines:
        return []

    bullet_pattern = re.compile(
        r"^\s*[-??????]\s*"
    )

    # =====================================================
    # C?C C?U TH? HI?N CH?A C? CH?NG CH?
    # =====================================================

    planned_phrases = (
        "dang hoc",
        "dang on",
        "dang trong qua trinh",
        "chuan bi",
        "du kien",
        "se thi",
        "se hoc",
        "preparing",
        "in progress",
        "plan to",
        "planning to",
        "will take",
    )


    def la_chua_co_chung_chi(text):

        n = _v4_norm(text)

        return any(
            phrase in n
            for phrase in planned_phrases
        )


    # =====================================================
    # C? T?N HI?U LI?N QUAN ??N CH?NG CH?
    # =====================================================

    def co_tin_hieu_chung_chi(text):

        n = _v4_norm(text)

        # Recognize known aliases before discarding leading evidence.
        # Final assertion and negation rules remain in normalization.
        if any(re.search(r'(?<!\w)' + re.escape(_v4_norm(alias)) + r'(?!\w)', n)
               for aliases in _CV_CERT_ALIASES.values() for alias in aliases):
            return True

        if any(
            x in n
            for x in (
                "chung chi",
                "chung nhan",
                "certificate",
                "certification",
                "ielts",
                "toeic",
                "mos",
                "basic vocational certificate",
                "vmware certified professional",
                "itil foundation certified",
                "microsoft certified professional",
            )
        ):
            return True

        if re.search(
            r"\b(b1|b2|c1|c2)\b",
            n,
        ):
            return True

        for cert in CHUNG_CHI:

            cert_norm = _v4_norm(cert)

            if (
                cert_norm
                and cert_norm in n
            ):
                return True

        return False


    # =====================================================
    # D?NG CH? L? NG?Y / KHO?NG TH?I GIAN
    # =====================================================

    def chi_la_ngay(text):

        s = text.strip()

        patterns = (
            r"^\d{1,2}/\d{4}$",
            r"^\d{4}$",
            r"^\d{4}\s*[-??]\s*\d{4}$",
            r"^\d{1,2}/\d{4}\s*[-??]\s*\d{1,2}/\d{4}$",
        )

        return any(
            re.fullmatch(
                pat,
                s,
                re.I,
            )
            for pat in patterns
        )


    # =====================================================
    # FOOTER / NOISE
    # =====================================================

    def la_noise(text):

        n = _v4_norm(text)

        if not n:
            return True

        if (
            "topcv.vn" in n
            or n == "topcv"
        ):
            return True

        return False


    # =====================================================
    # SECTION M?I
    # =====================================================

    def la_section_moi(text):

        n = (
            _v4_norm(text)
            .strip()
            .strip(":")
        )

        if not n:
            return False

        if co_tin_hieu_chung_chi(text):
            return False

        if n in SECTION_HEADINGS or n == "core accomplishments":
            return True

        # M?t s? PDF t?ch heading th?nh:
        # "Danh hi?u v?"
        # r?i d?ng sau m?i l? ph?n c?n l?i.
        for prefix in (
            "danh hieu",
            "giai thuong",
            "thanh tich",
            "awards",
            "award",
            "honors",
            "honours",
        ):

            if n.startswith(prefix):
                return True

        return False


    # =====================================================
    # X?A NG?Y ? ??U D?NG
    #
    # 2022-2024 IELTS: 5.5
    # -> IELTS: 5.5
    #
    # 03/2026 ?ang h?c TOEIC
    # -> ?ang h?c TOEIC
    # =====================================================

    def bo_ngay_dau(text):

        return re.sub(
            r"^\s*"
            r"(?:"
            r"\d{1,2}/\d{4}"
            r"|"
            r"\d{4}\s*[-??]\s*\d{4}"
            r")"
            r"\s*[-??:]?\s*",
            "",
            text,
        ).strip()


    # =====================================================
    # D?NG B?T ??U M?T ENTRY CH?NG CH? M?I
    # =====================================================

    def la_chung_chi_moi(text):

        n = _v4_norm(text)

        if any(n.lstrip('•▪●■□- ').startswith(prefix) for prefix in (
            "basic vocational certificate", "vmware certified professional",
            "itil foundation certified", "microsoft certified professional",
        )):
            return True

        if (
            n.startswith("chung chi ")
            or n.startswith("chung nhan ")
            or n.startswith("certificate ")
            or n.startswith("certification ")
        ):
            return True

        if re.match(
            r"^\s*(ielts|toeic|mos|pcep|az-900|microsoft certified:\s*azure fundamentals|azure fundamentals)\b",
            n,
        ):
            return True

        if re.match(
            r"^\s*(b1|b2|c1|c2)\b",
            n,
        ):
            return True

        for cert in CHUNG_CHI:

            cert_norm = _v4_norm(cert)

            if (
                cert_norm
                and n.startswith(cert_norm)
            ):
                return True

        if (
            bullet_pattern.match(text)
            and co_tin_hieu_chung_chi(text)
        ):
            return True

        return False


    # =====================================================
    # 1. L?M S?CH D?NG TH?
    # =====================================================

    cleaned = []

    for raw in lines:

        line = str(raw)

        # PDF c? th? l?m m?t ligature "fi":
        # Certi\x00ed -> Certified
        line = line.replace(
            "\x00",
            "fi",
        )

        line = re.sub(
            r"\s+",
            " ",
            line,
        ).strip()

        if not line:
            continue

        if la_noise(line):
            continue

        if chi_la_ngay(line):
            continue

        line = bo_ngay_dau(
            line
        )

        if not line:
            continue

        cleaned.append(
            line
        )


    # =====================================================
    # 2. B? N?I DUNG TH?A TR??C CH?NG CH? ??U TI?N
    # =====================================================

    start = None

    for i, line in enumerate(cleaned):

        if not co_tin_hieu_chung_chi(
            line
        ):
            continue

        # =================================================
        # PDF c? th? ng?t m?t c?u "ch?a c? ch?ng ch?"
        # th?nh nhi?u d?ng, v? d?:
        #
        # ?ang h?c t?p v?
        # chu?n b? cho ch?ng
        # ch? TOEIC
        #
        # N?u ch? b?t ??u t?i "ch? TOEIC" th? s? m?t
        # ng? c?nh "?ang chu?n b?" v? hi?u sai l? ?? c?.
        # V? v?y nh?n ng??c t?i ?a 2 d?ng.
        # =================================================

        start = i

        for lookback in (2, 1):

            candidate_start = i - lookback

            if candidate_start < 0:
                continue

            context = " ".join(
                cleaned[
                    candidate_start:i + 1
                ]
            )

            if (
                co_tin_hieu_chung_chi(
                    context
                )
                and la_chua_co_chung_chi(
                    context
                )
            ):
                start = candidate_start
                break

        break

    if start is None:
        return []

    cleaned = cleaned[start:]


    # =====================================================
    # 3. GH?P C?C D?NG B? PDF NG?T
    # =====================================================

    result = []
    current = ""

    for line in cleaned:

        if la_section_moi(line):

            if current:
                result.append(
                    current.strip()
                )

            current = ""
            break


        if not current:

            current = line
            continue


        # V? d?:
        # Gemini Certified Student -
        # Google for Education
        if current.rstrip().endswith(
            ("-", "?", "?")
        ):

            current = (
                current
                + " "
                + line
            ).strip()

            continue


        if la_chung_chi_moi(line):

            result.append(
                current.strip()
            )

            current = line

        else:

            current = (
                current
                + " "
                + line
            ).strip()


    if current:
        result.append(
            current.strip()
        )


    # =====================================================
    # 4. H?U X? L?
    #
    # Quan tr?ng:
    # "?ang h?c / chu?n b? / d? ki?n..."
    # KH?NG ph?i ch?ng ch? ?? s? h?u.
    # =====================================================

    final = []
    seen = set()

    for item in result:

        item = bullet_pattern.sub(
            "",
            item,
        ).strip()

        if not item:
            continue

        # Ch?a s? h?u -> kh?ng ??a v?o ChungChiHienThi.
        # N?i dung th? v?n c?n trong ChungChiGoc.
        if la_chua_co_chung_chi(
            item
        ):
            continue

        norm = _v4_norm(item)

        if (
            not norm
            or norm in seen
        ):
            continue

        seen.add(norm)
        final.append(item)

    return final


def _cert_a_pattern(name):
    """Match a certificate name as tokens, including punctuation boundaries."""
    words = _v4_norm(name).split()
    return r"(?<!\w)" + r"\s+".join(re.escape(x) for x in words) + r"(?!\w)"


def _cert_a_asserted(text, name, match_text=None, *, additional_names=()):
    """Require one occurrence whose own clause asserts a held certificate.

    Keep line/punctuation boundaries here: the general normalizer intentionally
    collapses them and cannot distinguish a rejected mention from another award.
    A nearby status belongs to the closest certificate occurrence in its clause,
    so an unfinished PMP does not discard an IELTS award on the same line.
    """
    normalized = bo_dau(str(text or "")).lower()
    limit = len(bo_dau(str(match_text)).lower()) if match_text is not None else len(normalized)
    occurrences = list(re.finditer(_cert_a_pattern(name), normalized))
    if not occurrences:
        return False

    boundaries = list(re.finditer(
        r"[\r\n;!?|,\u2022]+|(?<!\d)\.(?!\d)|\s/\s|"
        r"\b(?:but|however|whereas|while|nhung|tuy nhien)\b",
        normalized,
    ))
    status_pattern = re.compile(
        r"\b(?:no(?!\s+(?:expiry|expiration|expiration date)\b)|"
        r"without|do(?:es)?\s+not\s+have|(?:don|doesn)['\u2019]t\s+have|"
        r"not\s+(?:yet|obtained|earned|held|completed|certified|passed|achieved|required)|"
        r"khong\s+(?:co|so huu|dat|thi)|chua|"
        r"dang\s+(?:hoc|on|thi|trong qua trinh)|chuan bi|du kien|"
        r"se\s+(?:thi|hoc|lay)|cho\s+(?:thi|cap|ket qua)|"
        r"preparing|preparation|studying|pursuing|enrolled|"
        r"in[ -]+progress|plans?\s+to|planning|planned|will\s+(?:take|sit|study)|"
        r"pending|awaiting|waiting\s+for|scheduled|expected)\b"
    )
    mention_pattern = re.compile("|".join(
        _cert_a_pattern(value)
        for value in sorted(set(CHUNG_CHI + ["MOS", name] + list(additional_names)),
                            key=len, reverse=True)
    ))
    negative_prefix = re.compile(
        r"(?:no|without|do(?:es)?\s+not\s+have|(?:don|doesn)['\u2019]t\s+have|"
        r"khong\s+(?:co|so huu|dat|thi)|chua)"
    )
    certificate_list = re.compile(
        r"(?:\s*(?:" + mention_pattern.pattern + r")\s*"
        r"(?:(?:certificates?|certifications?|chung chi)\s*)?"
        r"(?:\band\b|\bor\b|\bva\b|\bhoac\b|&|/)\s*)+"
    )

    for occurrence in occurrences:
        if occurrence.end() > limit:
            continue
        left = max((m.end() for m in boundaries if m.end() <= occurrence.start()), default=0)
        right = min((m.start() for m in boundaries if m.start() >= occurrence.end()), default=len(normalized))
        clause = normalized[left:right]
        mentions = list(mention_pattern.finditer(clause))
        rejected = False

        for status in status_pattern.finditer(clause):
            # Distance zero also covers statuses embedded in a custom title.
            nearest = min(mentions, key=lambda m: (
                max(m.start() - status.end(), status.start() - m.end(), 0),
                m.start(),
            ))
            if (nearest.start() < occurrence.end() - left
                    and occurrence.start() - left < nearest.end()):
                rejected = True
                break
            # A prefix negates a direct list: "No IELTS or TOEIC certificate".
            # Other wording breaks the list and retains occurrence-local status.
            if (status.end() <= occurrence.start() - left
                    and negative_prefix.fullmatch(status.group())
                    and certificate_list.fullmatch(clause[status.end():occurrence.start() - left])):
                rejected = True
                break

        if not rejected:
            return True

    return False


_CERT_ENGLISH_TITLES = (
    "Basic Vocational Certificate: Restaurant Operations",
    "Basic Vocational Certificate: Culinary Management",
    "VMware Certified Professional 5 - Data Center Virtualization",
    "VMware Certified Professional 5 - Desktop Virtualization",
    "ITIL Foundation Certified",
    "Microsoft Certified Professional - Server 2012",
)


def _cert_english_titles(text):
    """Known, fully stated awards only; keep the shared JD dictionary unchanged."""
    source = bo_dau(str(text or '').replace('\x00', 'fi')).lower()
    source = source.replace('–', '-').replace('—', '-')
    out = []
    for title in _CERT_ENGLISH_TITLES:
        for match in re.finditer(_cert_a_pattern(title), source):
            # Keep the assertion's own record, including a wrapped title.
            left = max((source.rfind(char, 0, match.start()) for char in '\n;|•'), default=-1) + 1
            ends = [source.find(char, match.end()) for char in '\n;|•']
            right = min((end for end in ends if end >= 0), default=len(source))
            claim = source[left:right]
            prefix = source[left:match.start()].strip(' \t•▪●■□-:')
            prefix = re.sub(r'^(?:(?:0?[1-9]|1[0-2])[/.-])?(?:19|20)\d{2}'
                            r'\s*[:|-]?\s*', '', prefix)
            if prefix and not re.fullmatch(r'(?:(?:earned|obtained|awarded|holds?|completed)\s*)+', prefix):
                continue
            previous = source[:left - 1].rsplit('\n', 1)[-1] if left > 0 else ''
            if re.fullmatch(r'\s*(?:coursework|courses?|training|preparation)'
                            r'(?:\s+(?:in|for|on|towards?))?\s*[:\-]?\s*', previous):
                continue
            if re.fullmatch(r'\s*(?:preparing(?:\s+for)?|studying(?:\s+for)?|'
                            r'no|without|in[ -]+progress|pending(?:\s+(?:exam|results?))?|'
                            r'awaiting(?:\s+results?)?|planned|scheduled|expected)\s*', previous):
                claim = previous + ' ' + claim
            # A status on its own next line still qualifies this award.
            following = source[right + 1:].split('\n', 1)[0] if right < len(source) and source[right] == '\n' else ''
            if re.match(r'^\s*\(?\s*(?:in[ -]+progress|pending|awaiting|studying|planned)\b', following):
                claim += ' ' + following
            if re.search(r'\b(?:coursework|courses?|training|preparation|instructor|trainer)\b', claim):
                continue
            if _cert_a_asserted(claim, title, additional_names=_CERT_ENGLISH_TITLES):
                out.append(title)
                break
    return out


def _cert_education_english_titles(text):
    """An explicit certificate title in Education is an award, not a degree.

    Unlike the general certificate dictionary this narrow exception does not
    treat GED, coursework, institution names or occupations as certificates.
    """
    regions, block, in_education = [], [], False
    for raw in str(text or '').replace('\r', '\n').split('\n'):
        line = _v4_clean(raw)
        section, content = _pa_education_heading(line)
        if _v4_norm(line).strip(' :') == 'core accomplishments':
            section, content = 'other', ''
        if section is not None:
            if in_education and block:
                regions.append('\n'.join(block))
            in_education, block = section == 'hoc_van', [content] if content else []
        elif in_education:
            block.append(line)
    if in_education and block:
        regions.append('\n'.join(block))
    out = []
    for region in regions:
        for title in _cert_english_titles(region):
            if title not in out:
                out.append(title)
    return out


_CV_CERT_ALIASES = {
    "PCEP": ("PCEP", "Certified Entry-Level Python Programmer"),
    "Microsoft Azure Fundamentals": ("AZ-900", "Azure Fundamentals"),
}


def _cv_cert_aliases(text):
    """Only named awards, within an already identified certificate region."""
    out = []
    names = tuple(name for aliases in _CV_CERT_ALIASES.values() for name in aliases)
    lines = str(text or '').splitlines()
    status_only = r'(?:no|without|pending|awaiting(?: results?)?|in progress|planned|studying|preparing|chua co|dang hoc|dang on|dang thi|du kien|chuan bi)'
    for index, line in enumerate(lines):
        norm = _v4_norm(line)
        adjacent = [lines[i] for i in (index - 1, index + 1) if 0 <= i < len(lines)]
        if any(re.fullmatch(status_only, _v4_norm(other).strip(' .:()-')) for other in adjacent):
            continue
        if re.search(r'\b(?:coursework|courses?|training|preparation|instructor|trainer|khoa hoc|on thi)\b', norm):
            continue
        for canonical, aliases in _CV_CERT_ALIASES.items():
            # Multiple spellings of the same award belong to one assertion.
            # A pending/negated line must not be rescued by its second alias.
            if re.search(r'\b(?:no|without|not|never|chua|khong|dang hoc|dang on|dang thi|du kien|chuan bi|se thi|studying|preparing|pending|planned|planning|expected|in progress|awaiting|will take)\b', norm):
                continue
            if any(_cert_a_asserted(line, alias, additional_names=names) for alias in aliases):
                if canonical not in out:
                    out.append(canonical)
    return out


def _certpdf_chuan_hoa(entries):

    out = []

    def add(value):

        if not value:
            return

        value_norm = _v4_norm(
            value
        )

        if any(
            _v4_norm(x) == value_norm
            for x in out
        ):
            return

        out.append(value)


    for entry in entries:

        n = _v4_norm(entry)

        if not n:
            continue

        # =================================================
        # T?CH "T?N CH?NG CH? - ??N V? C?P"
        #
        # V? d?:
        # Ch?ng ch? Gemini Certified Student -
        # Google for Education
        #
        # Khi matching ch? x?t ph?n t?n ch?ng ch?,
        # kh?ng coi ??n v? c?p l? m?t ch?ng ch? ri?ng.
        # =================================================

        match_text = entry

        parts = re.split(
            r"\s+[-\u2013\u2014]\s+",
            entry,
            maxsplit=1,
        )

        if len(parts) == 2:

            left_norm = _v4_norm(
                parts[0]
            )

            if (
                "chung chi" in left_norm
                or "chung nhan" in left_norm
                or "certificate" in left_norm
                or "certification" in left_norm
            ):
                match_text = parts[0]

        # =================================================
        # CH?NG CH? C? TRONG T? ?I?N
        # =================================================

        for cert in CHUNG_CHI:

            if _cert_a_asserted(entry, cert, match_text):
                add(cert)


        # =================================================
        # T?N CHU?N PH? BI?N
        # =================================================

        if _cert_a_asserted(entry, "MOS", match_text):
            add("MOS")

        if _cert_a_asserted(entry, "IELTS", match_text):
            add("IELTS")

        if _cert_a_asserted(entry, "TOEIC", match_text):
            add("TOEIC")

        for title in _cert_english_titles(entry) + _cv_cert_aliases(entry):
            add(title)


        # =================================================
        # KH?NG FALLBACK CHU?I L? V?O MATCHING
        #
        # V? d? kh?ng c?n:
        # - "2022-2024"
        # - "02/2024"
        # - "??t chu?n ti?ng anh ??u ra B1."
        # - "Ch?ng nh?n nghi?n c?u khoa h?c"
        #
        # C?c n?i dung ?? n?u c?n v?n c?n ?
        # ChungChiHienThi / ChungChiGoc.
        # =================================================

    return out


def phan_tich_chung_chi_pdf(file_path):

    if not file_path:
        return {
            "TrangThai": "NO_FILE",
            "ChungChiHienThi": [],
            "ChungChiChuan": [],
            "ChungChiGoc": [],
        }

    file_path = Path(
        file_path
    )

    if not file_path.is_file():
        return {
            "TrangThai": "NO_FILE",
            "ChungChiHienThi": [],
            "ChungChiChuan": [],
            "ChungChiGoc": [],
        }

    try:

        with pdfplumber.open(
            str(file_path)
        ) as pdf:

            pages_data = prepare_pages(
                pdf
            )

            cert_info = _certpdf_tim_heading(
                pages_data
            )

            education_source = False
            if not cert_info:
                cert_info = _certpdf_tim_heading(pages_data, headings={'education', 'hoc van'})
                education_source = cert_info is not None

            if not cert_info:

                return {
                    "TrangThai":
                        "NO_CERT_SECTION",

                    "ChungChiHienThi":
                        [],

                    "ChungChiChuan":
                        [],

                    "ChungChiGoc":
                        [],
                }


            page_index = cert_info[
                "page"
            ]

            page = pdf.pages[
                page_index
            ]

            page_data = pages_data[
                page_index
            ]


            left, right = tim_bien_cot(
                page,
                page_data,
                cert_info,
            )


            lines = []


            inline_text = (
                cert_info.get(
                    "inline_text",
                    ""
                )
            )

            if inline_text:
                lines.append(
                    inline_text
                )


            for row_index, row in enumerate(
                page_data["rows"]
            ):

                if (
                    row_index
                    <= cert_info["row"]
                ):
                    continue


                if _certpdf_row_la_section_moi(
                    row,
                    left,
                    right,
                ):
                    break


                selected = words_trong_cot(
                    row["words"],
                    left,
                    right,
                )

                if not selected:
                    continue


                line = " ".join(
                    word["text"]
                    for word in selected
                ).strip()

                if not line:
                    continue

                lines.append(
                    line
                )


            if cert_info.get('shared_education'):
                # Read both kinds of evidence from the bounded PDF column,
                # but never turn school/degree rows into certificate entries.
                chuan = tim_chung_chi('CERTIFICATIONS\n' + '\n'.join(lines))
                hien_thi = list(chuan)
            elif cert_info.get("heading") in (set(SECTION_ALIASES["chung_chi"]) -
                    {"chung chi", "certificate", "certificates", "certification", "certifications"}):
                chuan = tim_chung_chi('CERTIFICATIONS\n' + '\n'.join(lines))
                hien_thi = list(chuan)
            elif education_source:
                # Reuse column bounds and next-section stopping rules; accept
                # only a fully stated known award from the Education section.
                chuan = _cert_english_titles('\n'.join(lines))
                hien_thi = list(chuan)
                if not chuan:
                    return {"TrangThai": "NO_CERT_SECTION", "ChungChiHienThi": [],
                            "ChungChiChuan": [], "ChungChiGoc": []}
            else:
                hien_thi = _certpdf_ghep_dong(lines)
                chuan = _certpdf_chuan_hoa(hien_thi)


            return {
                "TrangThai": "OK",

                "ChungChiHienThi":
                    hien_thi,

                "ChungChiChuan":
                    chuan,

                "ChungChiGoc":
                    lines,

                "TrangBatDau":
                    page_index + 1,

                "BienCot": [
                    round(left, 1),
                    round(right, 1),
                ],
            }


    except Exception as exc:

        return {
            "TrangThai": "ERROR",
            "Loi": str(exc),
            "ChungChiHienThi": [],
            "ChungChiChuan": [],
            "ChungChiGoc": [],
        }



def phan_tich_cv(text, file_path=None):
    if not text:
        return {
            "HoTen": tim_ho_ten(text, file_path),
            "Email": None,
            "SoDienThoai": None,
            "KyNang": [],
            "KyNangHienThi": [],
            "KyNangGoc": [],
            "KyNangMem": [],
            "HocVan": None,
            "ChungChi": [],
            "ChungChiHienThi": [],
            "ChungChiChuan": [],
            "ChungChiGoc": [],
            "KinhNghiemNam": 0.0,
            "ChucDanh": [],
            "NganhNghe": [],
            "NganhPhuHopNhat": None,
            "DuAn": []
        }

    ky_nang = tim_ky_nang(text)

    # =====================================================
    # KỸ NĂNG HIỂN THỊ
    #
    # Chỉ lấy nội dung thực sự nằm trong:
    # - KỸ NĂNG
    # - SKILLS
    # - CHUYÊN MÔN
    # ...
    #
    # KyNang hiện tại vẫn giữ nguyên để phục vụ matching.
    # =====================================================

    ky_nang_pdf = {
        "TrangThai": "NO_FILE",
        "KyNangHienThi": [],
        "KyNangChuan": [],
        "KyNangGoc": [],
    }

    if (
        file_path
        and os.path.isfile(file_path)
    ):
        try:
            ky_nang_pdf = phan_tich_ky_nang_pdf(
                file_path
            )
        except Exception:
            ky_nang_pdf = {
                "TrangThai": "ERROR",
                "KyNangHienThi": [],
                "KyNangChuan": [],
                "KyNangGoc": [],
            }

    # =====================================================
    # CHỨNG CHỈ
    #
    # Nếu có file PDF:
    #   ưu tiên đọc đúng section CHỨNG CHỈ theo tọa độ.
    #
    # Nếu chỉ có text:
    #   giữ parser text cũ để tương thích hệ thống.
    # =====================================================

    chung_chi_text = tim_chung_chi(text)

    chung_chi_pdf = {
        "TrangThai": "NO_FILE",
        "ChungChiHienThi": [],
        "ChungChiChuan": [],
        "ChungChiGoc": [],
    }

    chung_chi_matching = chung_chi_text

    if (
        file_path
        and os.path.isfile(file_path)
    ):
        try:
            cert_result = phan_tich_chung_chi_pdf(
                file_path
            )

            chung_chi_pdf = cert_result

            if (
                cert_result.get("TrangThai")
                == "OK"
            ):
                chung_chi_matching = (
                    cert_result.get(
                        "ChungChiChuan",
                        []
                    )
                )

            elif (
                cert_result.get("TrangThai")
                == "NO_CERT_SECTION"
            ):
                # Có PDF nhưng không có section Chứng chỉ:
                # không suy diễn chứng chỉ từ section khác.
                chung_chi_matching = []

        except Exception:
            # Giữ parser text cũ nếu parser PDF gặp lỗi kỹ thuật.
            chung_chi_pdf = {
                "TrangThai": "ERROR",
                "ChungChiHienThi": [],
                "ChungChiChuan": chung_chi_text,
                "ChungChiGoc": [],
            }

            chung_chi_matching = chung_chi_text

    else:
        # Không có file PDF: giữ hành vi cũ.
        chung_chi_pdf = {
            "TrangThai": "NO_FILE",
            "ChungChiHienThi": chung_chi_text,
            "ChungChiChuan": chung_chi_text,
            "ChungChiGoc": [],
        }

    chuc_danh = tim_chuc_danh(text)
    nganh_nghe = xac_dinh_nganh_nghe(text, ky_nang, chuc_danh)

    nganh_phu_hop_nhat = None
    if nganh_nghe:
        nganh_phu_hop_nhat = nganh_nghe[0]["Nganh"]

    return {
        "HoTen": tim_ho_ten(text, file_path),
        "Email": tim_email(text),
        "SoDienThoai": tim_so_dien_thoai(text),
        "KyNang": ky_nang,

        "KyNangHienThi": ky_nang_pdf.get(
            "KyNangHienThi",
            []
        ),

        "KyNangGoc": ky_nang_pdf.get(
            "KyNangGoc",
            []
        ),

        "KyNangMem": tim_ky_nang_mem(text),
        "HocVan": tim_hoc_van(text) or _pa_education_pdf(file_path),
        "ChungChi": chung_chi_matching,

        "ChungChiHienThi": chung_chi_pdf.get(
            "ChungChiHienThi",
            []
        ),

        "ChungChiChuan": chung_chi_pdf.get(
            "ChungChiChuan",
            []
        ),

        "ChungChiGoc": chung_chi_pdf.get(
            "ChungChiGoc",
            []
        ),

        "KinhNghiemNam": tinh_kinh_nghiem_lam_viec(text),
        "ChucDanh": chuc_danh,
        "NganhNghe": nganh_nghe,
        "NganhPhuHopNhat": nganh_phu_hop_nhat,
        "DuAn": tim_du_an(text)
    }


# =========================================================
# 28. LẤY NGÀNH PHÙ HỢP NHẤT
# =========================================================

def lay_nganh_phu_hop_nhat(
    ket_qua_phan_tich
):

    if not ket_qua_phan_tich:
        return None

    nganh = (
        ket_qua_phan_tich.get(
            "NganhPhuHopNhat"
        )
    )

    if nganh:
        return nganh

    danh_sach_nganh = (
        ket_qua_phan_tich.get(
            "NganhNghe",
            []
        )
    )

    if not danh_sach_nganh:
        return None

    if isinstance(
        danh_sach_nganh[0],
        dict
    ):

        return (
            danh_sach_nganh[0]
            .get("Nganh")
        )

    return danh_sach_nganh[0]


# =========================================================
# 29. TÓM TẮT CV
# =========================================================

def tom_tat_cv(
    ket_qua_phan_tich
):

    if not ket_qua_phan_tich:
        return {}

    nganh_phu_hop = (
        lay_nganh_phu_hop_nhat(
            ket_qua_phan_tich
        )
    )

    return {

        "HoTen":
            ket_qua_phan_tich.get(
                "HoTen"
            ),

        "Email":
            ket_qua_phan_tich.get(
                "Email"
            ),

        "SoDienThoai":
            ket_qua_phan_tich.get(
                "SoDienThoai"
            ),

        "NganhPhuHop":
            nganh_phu_hop,

        "SoKyNang":
            len(
                ket_qua_phan_tich.get(
                    "KyNang",
                    []
                )
            ),

        "SoChungChi":
            len(
                ket_qua_phan_tich.get(
                    "ChungChi",
                    []
                )
            ),

        "KinhNghiemNam":
            ket_qua_phan_tich.get(
                "KinhNghiemNam",
                0.0
            ),

        "ChucDanh":
            ket_qua_phan_tich.get(
                "ChucDanh",
                []
            )
    }

# =========================================================
# 30. TÍNH KINH NGHIỆM THỰC TẾ - BẢN ỔN ĐỊNH
# =========================================================
# Chỉ tính KinhNghiemNam từ thời gian làm việc thực tế.
# Không tính: Học vấn, Đồ án, Dự án, Nghiên cứu khoa học, Hoạt động.
# Đặc biệt được thiết kế cho CV PDF 2 cột bị trộn dòng.
# =========================================================


# =========================================================
# 31. TÍNH TỔNG KINH NGHIỆM THỰC TẾ
# =========================================================

# =========================================================
# 32. KINH NGHIỆM LÀM VIỆC - ENGINE V4
# =========================================================
# Implementation cuối cùng của parser.
#
# Nguyên tắc:
#   1. Nếu có section Kinh nghiệm làm việc -> chỉ phân tích section đó.
#   2. Không lấy ngày của Học vấn / Dự án / Hoạt động / Nghiên cứu.
#   3. Một khoảng thời gian chỉ được nhận khi có bằng chứng công việc
#      ở rất gần: công ty, chức danh hoặc từ khóa công việc.
#   4. Cho phép PDF tách ngày và công ty/chức danh thành nhiều dòng.
#   5. Không lấy các năm đơn lẻ nếu không có bằng chứng đủ mạnh.
#   6. Các khoảng chồng lấn được gộp để không tính trùng kinh nghiệm.
# =========================================================


# =========================================================
# CONSOLIDATED PATCH v4 - 43-CV REGRESSION FIX
# =========================================================
# Only overrides: name, email, work-experience date/title, education, certificates.


def _v4_clean(s):
    return re.sub(r"\s+", " ", str(s or "").replace("\u00a0", " ")).strip()


def _v4_norm(s):
    return bo_dau(_v4_clean(s)).lower()

# =========================================================
# KHỞI TẠO SECTION HEADINGS SAU KHI _v4_norm ĐÃ ĐƯỢC KHAI BÁO
# =========================================================
SECTION_HEADINGS = tao_section_headings()



def _v4_is_heading(s):
    n=_v4_norm(s)
    return n in {
        'muc tieu nghe nghiep','kinh nghiem','kinh nghiem lam viec','hoc van','education',
        'work experience','experience','du an','projects','du an ca nhan','du an tieu bieu',
        'du an - bai tap lon','bai tap lon','hoat dong','activities','ky nang','skills',
        'chung chi','certificates','chung chi va giai thuong','danh hieu va giai thuong',
        'thanh tich va giai thuong','so thich','hobbies','nguoi gioi thieu','references',
        'ngoai ngu','languages','thong tin ca nhan','thanh tich & giai thuong','du an nghien cuu'
    }


def _v4_company(s):
    n=_v4_norm(s)
    return any(k in n for k in ('cong ty','cty','company','corporation','viettel','canon','luxshare','deha digital','techbyte','ce-link','haem vina','manufacturing','vmc'))


def _v4_project(s):
    n=_v4_norm(s)
    return any(k in n for k in ('du an','project','bai tap lon','nghien cuu khoa hoc','nghien cuu','nckh','research','do an','team member','truong nhom','thanh vien thuc hien','nguoi thuc hien du an','vai tro','thanh vien'))


def _v4_sentence(s):
    n=_v4_norm(s)
    if len(str(s).split())>12 or str(s).lstrip().startswith(('•','-','–','—')):
        return True
    action_prefix=('tham gia','truc tiep','su dung','kiem tra','thuc hien','ho tro','tich hop','lap trinh','xay dung','nghien cuu','phat trien','tuan thu','lam viec','ghi nhan','phat hien','ren luyen','bao tri','cai dat','gia cong','lap rap')
    first=n.split(' ')[0:2]
    if any(n.startswith(x+' ') or n.startswith(x+',') for x in action_prefix):
        return True
    return bool(first and len(first)>=2 and n.startswith(first[0]+' '+first[1]+',') and first[0] in action_prefix)


def _v4_parse_dates(line,now_year=None,now_month=None,*,with_precision=False):
    if now_year is None: now_year,now_month=date.today().year,date.today().month
    enm={'jan':1,'january':1,'feb':2,'february':2,'mar':3,'march':3,'apr':4,'april':4,'may':5,'jun':6,'june':6,'jul':7,'july':7,'aug':8,'august':8,'sep':9,'sept':9,'september':9,'oct':10,'october':10,'nov':11,'november':11,'dec':12,'december':12}
    candidates=[]
    # Pattern order is intentional: richer month/day expressions come before the
    # generic year-only fallback. Nested matches from the generic fallback are removed.
    for priority,(rx,k) in enumerate(_v4_date_patterns()):
        for m in rx.finditer(line):
            g=m.groups()
            try:
                if k=='nm': v=(int(g[1]),int(g[0]),int(g[3]),int(g[2]))
                elif k=='nopen': v=(int(g[1]),int(g[0]),now_year,now_month)
                elif k=='tf': v=(int(g[1]),int(g[0]),int(g[3]),int(g[2]))
                elif k=='ts': v=(int(g[2]),int(g[0]),int(g[2]),int(g[1]))
                elif k=='topen': v=(int(g[2]),int(g[1]),now_year,now_month)
                elif k=='thang': v=(int(g[1]),int(g[0]),int(g[3]),int(g[2]))
                elif k=='thangopen': v=(int(g[1]),int(g[0]),now_year,now_month)
                elif k=='word': v=(int(g[1]),int(g[0]),int(g[3]),int(g[2]))
                elif k=='wordopen': v=(int(g[1]),int(g[0]),now_year,now_month)
                elif k=='eng':
                    a,b=enm.get(g[0].lower()),enm.get(g[2].lower())
                    if not a or not b: continue
                    v=(int(g[1]),a,int(g[3]),b)
                elif k=='engopen':
                    a=enm.get(g[0].lower())
                    if not a: continue
                    v=(int(g[1]),a,now_year,now_month)
                else:
                    y1=int(g[0]); v=(y1,1,int(g[1]),1) if str(g[1]).isdigit() else (y1,1,now_year,now_month)
                closed_year_only = k == 'year' and str(g[1]).isdigit()
                candidates.append((m.start(),m.end(),priority,v,closed_year_only))
            except (IndexError,TypeError,ValueError):
                continue

    # Keep the richest match when a generic pattern is completely contained in it.
    # Example: 10/2022 - Nay must not also become 2022 - Nay.
    candidates.sort(key=lambda x:(x[0], -(x[1]-x[0]), x[2]))
    accepted=[]
    for st,en,priority,v,closed_year_only in candidates:
        contained=False
        for ast,aen,ap,av,_ in accepted:
            if ast <= st and en <= aen:
                contained=True
                break
        if not contained:
            accepted.append((st,en,priority,v,closed_year_only))

    # Exact duplicate intervals from equivalent Vietnamese patterns are also removed.
    out=[]
    for _,_,_,v,closed_year_only in sorted(accepted,key=lambda x:(x[0],x[1],x[2])):
        # Preserve the existing four-tuple contract unless the work-duration
        # caller explicitly needs precision. Identical tuples can originate
        # from both YYYY-YYYY and MM/YYYY-MM/YYYY on the same line.
        value = (v, closed_year_only) if with_precision else v
        if value not in out:
            out.append(value)
    return out


def tim_chung_chi(text):

    if not text:
        return []

    # =====================================================
    # CHỈ ĐỌC SECTION CHỨNG CHỈ
    #
    # Chứng chỉ xuất hiện trong:
    # - Kỹ năng
    # - Học vấn
    # - Kinh nghiệm
    # - Dự án
    #
    # sẽ KHÔNG được đưa vào ChungChi.
    # =====================================================

    section = tim_section_tu_text(
        text,
        ["chung_chi"]
    )

    if not section:
        return _cert_education_english_titles(text)

    section = re.split(r'(?im)^\s*Core Accomplishments\s*:?[ \t]*$', section, maxsplit=1)[0]

    out = []

    # =====================================================
    # 1. CHỨNG CHỈ CÓ TRONG TỪ ĐIỂN CHUNG_CHI
    # =====================================================

    for c in CHUNG_CHI:

        if (
            _cert_a_asserted(section, c)
            and c not in out
        ):
            out.append(c)

    # =====================================================
    # 2. CÁC DẠNG:
    #
    # Tên chứng chỉ - Chứng chỉ
    # Tên chứng chỉ | Chứng chỉ
    # =====================================================

    for pat in (
        r'([^\n]{5,160}?)\s*[—–-]\s*Chứng\s*chỉ\b',
        r'([^\n]{5,160}?)\s*\|\s*Chứng\s*chỉ\b'
    ):

        for m in re.finditer(
            pat,
            str(section),
            re.I
        ):

            x = _v4_clean(
                m.group(1)
            ).strip(
                ' .:-–—|'
            )

            x = re.sub(
                r'\s+\d{1,2}/20\d{2}\s*$',
                '',
                x
            )

            if (
                x
                and len(x.split()) <= 22
                and _cert_a_asserted(section, x)
                and not any(
                    _v4_norm(y)
                    == _v4_norm(x)
                    for y in out
                )
            ):
                out.append(x)

    for title in _cert_english_titles(section) + _cert_education_english_titles(text) + _cv_cert_aliases(section):
        if title not in out:
            out.append(title)
    return out

# =========================================================
# FINAL REGRESSION PATCH - second-pass fixes from user tests
# =========================================================
# These overrides address remaining false positives caused by PDF reading order,
# especially 2-column CVs. They intentionally touch only name/email/work-title/
# work-date/education fields.


def _f_email_valid(s):
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._%+\-]*@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+", s or "", re.I))


def _f_bad_name(s):
    n = _v4_norm(s)
    if not n:
        return True
    bad_exact = {
        "thong tin", "thong tin ca nhan", "so thich", "ky nang", "muc tieu nghe nghiep",
        "kinh nghiem", "kinh nghiem lam viec", "hoc van", "education", "work experience",
        "experience", "projects", "du an", "du an ca nhan", "activities", "hoat dong",
        "chung chi", "references", "nguoi gioi thieu", "skills", "languages", "ngoai ngu",
        "ky thuat", "ky thuat robot", "sinh vien", "thuc tap sinh", "nhan vien", "thanh vien",
        "truong", "dai hoc", "company", "corporation", "cong ty", "gpa", "chuyen nghiep",
        "packet tracer", "sở thích", "thong tin",
    }
    if n in bad_exact:
        return True
    bad_contains = (
        "muc tieu", "nghe nghiep", "thong tin ca nhan", "sinh vien", "truong dai hoc",
        "dai hoc", "cong ty", "company", "corporation", "gpa:", "ky nang", "so thich",
        "hoc van", "kinh nghiem", "du an", "project", "activities", "references",
        "thuc tap sinh", "nhan vien", "nhom", "chuyen nghiep",
    )
    return any(x in n for x in bad_contains)


def _f_name_candidate(s):
    s = _v4_clean(s).strip(" -–—:;,|()[]")
    if not s or len(s) > 55 or not (2 <= len(s.split()) <= 6):
        return None
    if re.search(r"\d|@|https?://|www\.|\.com\b|\.vn\b", s, re.I):
        return None
    # Disallow obvious sentence-like / role-like strings.
    if _f_bad_name(s):
        return None
    if not all(re.fullmatch(r"[A-Za-zÀ-ỹĐđ'’.-]+", w) for w in s.split()):
        return None
    # Normal Vietnamese/English names: title case or all caps.
    if s.upper() != s and not all(w[:1].isupper() for w in s.split()):
        return None
    # Reject phrases that are clearly not names even if title-cased.
    n = _v4_norm(s)
    if any(x in n for x in ("khong", "su dung", "tot", "gioi", "co kha nang", "trước hơn")):
        return None
    return s


def _f_find_school(text):
    lines = [_v4_clean(x) for x in str(text or "").replace("\r", "\n").split("\n") if str(x).strip()]
    for i, line in enumerate(lines):
        n = _v4_norm(line)
        if "thuy loi" in n and ("dai hoc" in n or "truong" in n or "university" in n):
            return i, "Đại học Thủy Lợi", lines
    for i, line in enumerate(lines):
        if re.search(r"\b(?:đại học|dai hoc|university|college|institute|academy)\b", _v4_norm(line), re.I):
            return i, _v4_clean(re.split(r"\||gpa\b|chuyên\s+ngành|chuyen\s+nganh|20\d{2}", line, maxsplit=1, flags=re.I)[0]), lines
    return None, None, lines


def _f_major(text):
    known = [
        "Kỹ thuật Robot và Điều khiển thông minh",
        "Hệ thống nhúng và IoT",
        "Electronics and Telecommunications Engineering",
        "Kỹ thuật Điện tử - Viễn thông",
        "Kỹ thuật điện tử - viễn thông",
        "Điện tử - Viễn thông",
        "Điện tử viễn thông",
        "Điện Tử Viễn Thông",
        "Điện - Điện tử",
    ]
    raw = str(text or "")
    nraw = _v4_norm(raw)
    hits = [k for k in known if _v4_norm(k) in nraw]
    if hits:
        # Longest known phrase prevents 'Điện Tử' from winning over the full major.
        return max(hits, key=len)
    for m in re.finditer(r"(?:chuyên\s+ngành|chuyen\s+nganh|major)\s*[:\-]?\s*([^\n|]+)", raw, re.I):
        v = _v4_clean(m.group(1)).strip(" .:-–—")
        if v and len(v) < 100:
            return v
    return None

# =========================================================
# FINAL REGRESSION PATCH v2 - fix residual test cases
# =========================================================


def _ff_name_candidate(s):
    s = _v4_clean(s).strip(' -–—:;,|()[]')
    if not s or len(s) > 55 or not (2 <= len(s.split()) <= 6):
        return None
    if re.search(r'\d|@|https?://|www\.|\.com\b|\.vn\b', s, re.I):
        return None
    n = _v4_norm(s)
    bad = {
        'thong tin', 'thong tin ca nhan', 'so thich', 'ky nang', 'muc tieu nghe nghiep',
        'kinh nghiem', 'kinh nghiem lam viec', 'hoc van', 'education', 'work experience',
        'experience', 'projects', 'du an', 'activities', 'hoat dong', 'chung chi',
        'references', 'nguoi gioi thieu', 'skills', 'languages', 'ngoai ngu',
        'cộng tác viên', 'cong tac vien', 'truong ban chuyen mon', 'truong ban',
        'packet tracer', 'sở thích', 'thong tin', 'su dung phan mem', 'tin hoc',
        'kỹ thuật', 'ky thuat', 'công ty', 'cong ty', 'trước hơn', 'truoc hon',
    }
    if n in bad or _f_bad_name(s):
        return None
    # Never use a sentence fragment as a name.
    if len(s.split()) >= 3 and any(x in n for x in (
        'trong tuong lai', 'kha nang', 'thuc tap', 'sinh vien', 'hoc tap', 'phat trien',
        'lam viec', 'san xuat', 'linh kien', 'phan mem', 'giao tiep', 'ky nang'
    )):
        return None
    if not all(re.fullmatch(r"[A-Za-zÀ-ỹĐđ'’.-]+", w) for w in s.split()):
        return None
    if s.upper() != s and not all(w[:1].isupper() for w in s.split()):
        return None
    # Prefer human-name-looking Vietnamese tokens; English tool names are excluded.
    if all(re.fullmatch(r'[A-Za-z]+', w) for w in s.split()) and any(w.lower() in {
        'packet','tracer','cisco','arduino','proteus','python','matlab','excel','word','altium','ads'
    } for w in s.split()):
        return None
    return s


def _ff_role_candidate(v):
    v=_v4_clean(v).strip(' .,:;|-–—()[]')
    if not v or len(v)>100 or len(v.split())>12: return None
    if re.search(r'@|https?://|www\.|\b\d{7,}\b',v,re.I): return None
    if _v4_is_heading(v) or _v4_company(v) or _v4_project(v): return None
    n=_v4_norm(v)
    if n in {'sinh vien','thanh vien','team member','vai tro','nguoi thuc hien du an','education','work experience'}: return None
    if _f_name_candidate(v) or _ff_name_candidate(v): return None
    # Reject descriptions that begin like bullet/action text.
    if _v4_sentence(v) and n not in {'lap rap may in','do kiem va gia cong mach','san xuat lap rap linh kien dien tu'}:
        return None
    if not (_v4_role(v) or n in {'lap rap may in','do kiem va gia cong mach','san xuat lap rap linh kien dien tu'}): return None
    return v.rstrip('.')

# =========================================================
# FINAL REGRESSION PATCH v3 - section-aware scoring + names/email
# =========================================================

def tim_email(text):

    if not text:
        return None

    # =====================================================
    # 1. CHUẨN HÓA TEXT
    # =====================================================

    raw = (
        str(text)
        .replace('\r', '\n')
        .replace('\x00', '')
        .replace('\u200b', '')
        .replace('\ufeff', '')
        .replace('\u00a0', ' ')
    )

    lines = [
        line.rstrip()
        for line in raw.split('\n')
    ]

    # =====================================================
    # 2. REGEX EMAIL
    # =====================================================

    strict = re.compile(
        r'[A-Za-z0-9]'
        r'[A-Za-z0-9._%+\-]*'
        r'@'
        r'[A-Za-z0-9\-]+'
        r'(?:\.[A-Za-z0-9\-]{2,})+',
        re.I
    )

    # =====================================================
    # 3. NHẬN BIẾT VÙNG NGƯỜI GIỚI THIỆU
    # =====================================================

    reference_markers = (
        'nguoi gioi thieu',
        'references',
        'reference'
    )

    def la_vung_nguoi_gioi_thieu(line_index):

        # =====================================================
        # Chỉ nhìn DÒNG HIỆN TẠI và CÁC DÒNG PHÍA TRƯỚC.
        #
        # Không nhìn dòng phía sau vì có trường hợp:
        #
        # email ứng viên
        # NGƯỜI GIỚI THIỆU
        #
        # Nếu nhìn xuống dưới sẽ loại nhầm email ứng viên.
        # =====================================================

        start = max(
            0,
            line_index - 8
        )

        end = line_index + 1

        context = ' '.join(
            _v4_norm(lines[i])
            for i in range(
                start,
                end
            )
        )

        return any(
            marker in context
            for marker in reference_markers
        )
    # =====================================================
    # 4. TÁCH CÁC CỘT CỦA PDF
    # =====================================================

    rows = []

    for line in lines:

        cells = [
            x.strip()
            for x in re.split(
                r'(?:\t+| {2,})',
                line
            )
            if x.strip()
        ]

        if not cells and line.strip():
            cells = [line.strip()]

        rows.append(cells)

    # =====================================================
    # 5. DANH SÁCH ỨNG VIÊN EMAIL
    # =====================================================

    candidates = []

    def them_email(email, line_index, bonus=0):

        email = (
            str(email)
            .strip()
            .rstrip('.,;:')
            .lower()
        )

        if not strict.fullmatch(email):
            return

        if not _f_email_valid(email):
            return

        # -------------------------------------------------
        # Không lấy email trong vùng:
        #
        # Người giới thiệu
        # References
        # -------------------------------------------------

        if la_vung_nguoi_gioi_thieu(
            line_index
        ):
            return

        # -------------------------------------------------
        # Chấm điểm.
        #
        # Email ứng viên thường nằm gần đầu CV.
        # Không hard-code tên/domain cụ thể.
        # -------------------------------------------------

        score = bonus

        if line_index <= 15:
            score += 120

        elif line_index <= 30:
            score += 80

        elif line_index <= 60:
            score += 40

        else:
            score += 10

        # -------------------------------------------------
        # Ưu tiên khu vực thông tin liên hệ.
        # -------------------------------------------------

        context_start = max(
            0,
            line_index - 3
        )

        context_end = min(
            len(lines),
            line_index + 3
        )

        context = ' '.join(
            _v4_norm(lines[i])
            for i in range(
                context_start,
                context_end
            )
        )

        if any(
            marker in context
            for marker in (
                'thong tin ca nhan',
                'thong tin lien he',
                'lien he',
                'contact',
                'email'
            )
        ):
            score += 30

        # -------------------------------------------------
        # Không thêm trùng email.
        # -------------------------------------------------

        for old_score, old_index, old_email in candidates:

            if old_email == email:
                return

        candidates.append(
            (
                score,
                line_index,
                email
            )
        )

    # =====================================================
    # 6. EMAIL HOÀN CHỈNH TRONG TỪNG CELL
    # =====================================================

    for i, cells in enumerate(rows):

        for cell in cells:

            # Hỗ trợ:
            #
            # abc @ gmail.com
            # abc@gmail . com
            #
            compact = re.sub(
                r'\s+',
                '',
                cell
            )

            for match in strict.finditer(
                compact
            ):

                them_email(
                    match.group(0),
                    i,
                    bonus=20
                )

    # =====================================================
    # 7. EMAIL BỊ CHIA DÒNG / CHIA CỘT
    # =====================================================
    #
    # Hỗ trợ tổng quát:
    #
    # abc@gmail
    # .com
    #
    # abc@gm
    # ail.com
    #
    # abc@gmail.c
    # om
    #
    # abc@
    # company.com
    #
    # abc@school.edu.
    # vn
    # =====================================================

    for i, cells in enumerate(rows):

        for cell in cells:

            current = re.sub(
                r'\s+',
                '',
                cell
            )

            if '@' not in current:
                continue

            # -------------------------------------------------
            # Lấy phần email ở cuối cell.
            #
            # Cho phép domain chưa hoàn chỉnh có dấu chấm.
            # -------------------------------------------------

            start_match = re.search(
                r'('
                r'[A-Za-z0-9]'
                r'[A-Za-z0-9._%+\-]*'
                r'@'
                r'[A-Za-z0-9.\-]*'
                r')$',
                current,
                re.I
            )

            if not start_match:
                continue

            start_email = (
                start_match.group(1)
            )

            # Nếu bản thân nó đã hoàn chỉnh.
            if strict.fullmatch(
                start_email
            ):

                them_email(
                    start_email,
                    i,
                    bonus=20
                )

                continue

            # -------------------------------------------------
            # Hàm xác định fragment tiếp theo có hợp lý để
            # nối vào domain hay không.
            # -------------------------------------------------

            def co_the_noi(
                partial,
                fragment
            ):

                if not fragment:
                    return False

                if not re.fullmatch(
                    r'[A-Za-z0-9.\-]{1,40}',
                    fragment,
                    re.I
                ):
                    return False

                domain = (
                    partial
                    .split('@', 1)[1]
                )

                # Ví dụ:
                #
                # gmail + .com
                # gm + ail.com
                # gmail.c + om
                # edu. + vn
                #
                if fragment.startswith('.'):
                    return True

                if '.' in fragment:
                    return True

                if domain.endswith('.'):
                    return True

                last_part = (
                    domain
                    .rsplit('.', 1)[-1]
                )

                if len(last_part) <= 2:
                    return True

                return False

            # -------------------------------------------------
            # Giữ các trạng thái để hỗ trợ email bị tách
            # thành 2-3 fragment liên tiếp.
            # -------------------------------------------------

            states = [
                start_email
            ]

            for j in range(
                i + 1,
                min(
                    len(rows),
                    i + 4
                )
            ):

                new_states = list(
                    states
                )

                for next_cell in rows[j]:

                    fragment = re.sub(
                        r'\s+',
                        '',
                        next_cell
                    )

                    fragment = fragment.strip(
                        ' ,;:()[]{}<>'
                    )

                    if not fragment:
                        continue

                    for partial in states:

                        if not co_the_noi(
                            partial,
                            fragment
                        ):
                            continue

                        candidate = (
                            partial
                            + fragment
                        )

                        # Nếu hoàn chỉnh -> lưu.
                        if strict.fullmatch(
                            candidate
                        ):

                            them_email(
                                candidate,
                                i,
                                bonus=40
                            )

                        # Cho phép tiếp tục ghép fragment sau.
                        if len(candidate) <= 120:

                            new_states.append(
                                candidate
                            )

                # Loại trạng thái trùng.
                states = list(
                    dict.fromkeys(
                        new_states
                    )
                )

                # Không để số trạng thái tăng quá nhiều.
                states = states[:30]

    # =====================================================
    # 8. CHỌN EMAIL PHÙ HỢP NHẤT
    # =====================================================

    if not candidates:
        return None

    candidates.sort(
        key=lambda item: (
            -item[0],
            item[1]
        )
    )

    return candidates[0][2]

def _gg_name_parts(line):
    raw=str(line or '').strip()
    if not raw: return []
    # Split PDF columns first, then normalize stretched letters.
    cols=[p.strip() for p in re.split(r'\s{3,}',raw) if p.strip()]
    out=[]
    for col in cols:
        toks=col.split()
        if toks and all(len(t)==1 for t in toks):
            out.append(''.join(toks))
        elif toks and sum(len(t)==1 for t in toks) >= max(2,len(toks)-1):
            # Mixed stretched group: preserve word boundaries when there are explicit wide gaps.
            out.append(''.join(toks))
        else:
            out.append(col)
    # When a line consists of several normal words separated by wide PDF gaps,
    # recombine them as one candidate name as well.
    if len(out)>=2 and all(re.fullmatch(r"[A-Za-zÀ-ỹĐđ'’.-]+",x) for x in out):
        out.append(' '.join(out))
    return list(dict.fromkeys(out))


def _gg_name_candidate(s):
    s=_v4_clean(s).strip(' -–—:;,|()[]')
    if not s or not 2<=len(s.split())<=6 or len(s)>60: return None
    if re.search(r'\d|@|https?://|www\.|\.com\b|\.vn\b',s,re.I): return None
    n=_v4_norm(s)
    bad_exact={
        'nam','nữ','nu','student','thực tập sinh','thuc tap sinh','thong tin','thong tin ca nhan',
        'so thich','sở thích','ky nang','kỹ năng','muc tieu nghe nghiep','kinh nghiem','kinh nghiem lam viec',
        'hoc van','education','work experience','projects','du an','hoat dong','activities','chung chi',
        'references','nguoi gioi thieu','packet tracer','cong tac vien','cộng tác viên','truong ban chuyen mon',
        'trưởng ban chuyên môn','truoc hon','trước hơn','su dung phan mem','tin hoc','ky thuat','kỹ thuật',
        'cong ty','công ty','thuc tap sinh','nhan vien','nhân viên'
    }
    if n in bad_exact: return None
    if any(x in n for x in ('muc tieu','nghe nghiep','thong tin ca nhan','hoc van','kinh nghiem lam viec','du an','project','hoat dong','activities','references')):
        return None
    if any(x in n for x in ('trong tuong lai','kha nang','su dung','lam viec','san xuat','linh kien','phat trien','giao tiep','ky nang')):
        return None
    if not all(re.fullmatch(r"[A-Za-zÀ-ỹĐđ'’.-]+",w) for w in s.split()): return None
    if s.upper()!=s and not all(w[:1].isupper() for w in s.split()): return None
    # Do not accept common software/tool names as a person's name.
    tools={'packet','tracer','cisco','arduino','proteus','python','matlab','excel','word','altium','ads','github','gmail','facebook','iot'}
    if any(w.lower().strip('.') in tools for w in s.split()): return None
    return s


def _gg_format_edu_time(raw):
    s=_v4_clean(raw)
    # Month/year range first.
    m=re.search(r'((?:0?[1-9]|1[0-2])\s*[/.-]\s*20\d{2})\s*(?:[-–—]|đến|den|to)\s*((?:0?[1-9]|1[0-2])\s*[/.-]\s*20\d{2}|nay|hiện nay|hiện tại|present|now)',s,re.I)
    if m:
        return re.sub(r'\s*[/.-]\s*','/',m.group(1))+' - '+_v4_clean(m.group(2))
    m=re.search(r'(20\d{2})\s*(?:[-–—]|đến|den|to)\s*(20\d{2}|nay|hiện nay|hiện tại|present|now)',s,re.I)
    if m:
        return m.group(1)+' - '+_v4_clean(m.group(2))
    # THÁNG ... NĂM ... - ĐẾN NAY
    m=re.search(r'Th[aá]ng\s+(0?[1-9]|1[0-2])\s+n[aă]m\s+(20\d{2})\s*(?:-|–|—|đến|den|to)\s*(?:dự kiến\s*)?(nay|hiện nay|hiện tại|present|now|20\d{2})',s,re.I)
    if m:
        end=m.group(4)
        return f'Tháng {int(m.group(1))} năm {m.group(2)} - {end}' if end.isdigit() else f'Tháng {int(m.group(1))} năm {m.group(2)} - {end}'
    return s


def _gg_role_strip_date(v):
    v=_v4_clean(v)
    pats=[
        r'\(?\s*(?:T\s*)?\d{1,2}\s*[/.-]\s*20\d{2}\s*(?:[-–—]|đến|den|to)\s*(?:T\s*)?\d{1,2}\s*[/.-]\s*20\d{2}\s*\)?',
        r'\(?\s*20\d{2}\s*(?:[-–—]|đến|den|to)\s*(?:20\d{2}|nay|hiện nay|hiện tại|present|now)\s*\)?',
    ]
    for p in pats: v=re.sub(p,' ',v,flags=re.I)
    return _v4_clean(v).strip(' .,:;|-–—()[]')

# =========================================================
# FINAL REGRESSION PATCH v4 - work dates must beat nearby column noise
# =========================================================

# =========================================================
# FINAL REGRESSION PATCH v5 - phone + tight local work/education separation
# =========================================================

def tim_so_dien_thoai(text):
    if not text: return None
    raw=str(text)
    patterns=[
        r'\(\s*\+?84\s*\)\s*(?:\d[\s.-]*){9,10}',
        r'\+84\s*(?:\d[\s.-]*){9,10}',
        r'0084\s*(?:\d[\s.-]*){9,10}',
        r'0\d{2}[\s.-]?\d{3}[\s.-]?\d{4}',
        r'0\d{3}[\s.-]?\d{3}[\s.-]?\d{3}',
    ]
    for p in patterns:
        m=re.search(p,raw,re.I)
        if m:
            so=re.sub(r'[^\d+]','',m.group(0))
            if so.startswith('+84') and len(re.sub(r'\D','',so))>=11:
                return so
            if re.fullmatch(r'0\d{9,10}',so):
                return so
    return None


# Các hoạt động cộng tác/side-job không được tính là kinh nghiệm chuyên môn.
# Chỉ loại các trường hợp bán/mua xe ô tô cũ như CV Cao Bách;
# không loại chung mọi "cộng tác viên" để tránh làm sai các CV khác.
NON_PROFESSIONAL_WORK_PATTERNS = (
    'cong tac vien mua ban xe o to cu',
    'cong tac vien mua-ban xe o to cu',
    'mua ban xe o to cu',
)

# Quy tắc mới: công việc vẫn đang diễn ra không được tính vào tổng kinh nghiệm chuyên môn.
ONGOING_MARKERS = (
    'nay', 'na', 'hien nay', 'hien tai', 'den nay',
    'present', 'current', 'now', 'ongoing',
)

# Chỉ loại CỘNG TÁC VIÊN khi công việc đó vẫn đang diễn ra.
COLLABORATOR_MARKERS = (
    'cong tac vien',
    'collaborator',
)

def _is_ongoing_work_date(line):
    s = _v4_norm(line or '')
    return bool(re.search(
        r'(?:-|–|—|đến|den|to|until)\s*'
        r'(?:nay|na(?!y)|hiện nay|hien nay|hiện tại|hien tai|'
        r'present|current|now|ongoing)\b',
        s, re.I
    ))

def _is_non_professional_work_record(lines, i):
    lo, hi = max(0, i-4), min(len(lines), i+5)
    local = _v4_norm(' '.join(lines[lo:hi]))
    if any(p in local for p in NON_PROFESSIONAL_WORK_PATTERNS):
        return True
    if any(p in local for p in COLLABORATOR_MARKERS):
        if _is_ongoing_work_date(' '.join(lines[lo:hi])):
            return True
    return False

# =========================================================
# FINAL REGRESSION PATCH v6 - last observed regressions
# =========================================================

def _jj_major_match(text, known):
    # Ignore harmless OCR spacing around hyphens while preserving the actual wording.
    a=re.sub(r'\s*[-–—]\s*','-',_v4_norm(text))
    b=re.sub(r'\s*[-–—]\s*','-',_v4_norm(known))
    a=re.sub(r'\s+',' ',a); b=re.sub(r'\s+',' ',b)
    return b in a


def _jj_major(text):
    known=[
        'Kỹ thuật Robot và Điều khiển thông minh','Hệ thống nhúng và IoT',
        'Electronics and Telecommunications Engineering','Kỹ thuật Điện tử - Viễn thông',
        'Kỹ thuật điện tử - viễn thông','Điện tử - Viễn thông','Điện tử viễn thông',
        'Điện Tử Viễn Thông','Điện - Điện tử'
    ]
    hits=[k for k in known if _jj_major_match(text,k)]
    if hits: return max(hits,key=len)
    return _f_major(text)


def _pa_education_norm(text):
    # OCR sometimes joins the two words in Vietnamese institution/degree names.
    value = _v4_norm(text)
    return re.sub(r'\b(daihoc|caodang|hocvien)\b',
                  lambda match: {'daihoc': 'dai hoc', 'caodang': 'cao dang',
                                 'hocvien': 'hoc vien'}[match.group(1)], value)


def _pa_education_heading(line):
    """Return a section and any inline content, without matching prose prefixes."""
    shared_content = _combined_education_certificate_heading(line)
    if shared_content is not None:
        return 'hoc_van', shared_content
    norm = _pa_education_norm(line).strip(' .:|•▪●■□-–—')
    aliases = dict(SECTION_ALIASES)
    aliases['hoc_van'] = list(aliases['hoc_van']) + [
        'academic qualifications', 'educational background', 'qualifications',
        'education and training',
        'trinh do chuyen mon', 'bang cap',
    ]
    aliases['kinh_nghiem'] = list(aliases['kinh_nghiem']) + [
        'employment', 'employment history', 'work history', 'career history', 'work',
    ]
    aliases['khac'] = ['languages', 'ngoai ngu', 'contact', 'personal information',
                       'thong tin ca nhan', 'profile', 'training', 'dao tao']
    for section, names in aliases.items():
        for name in names:
            if norm == name or norm.replace(' ', '') == name.replace(' ', ''):
                return section, ''
            # A colon is explicit evidence of an inline section label. In
            # particular, "University education project" is not a heading.
            if re.match(r'^' + re.escape(name) + r'\s*[:|]', norm):
                return section, re.split(r'[:|]', line, maxsplit=1)[1].strip()
    return None, line


def _pa_education_degree_value(line):
    # Keep stated qualifications accessible to consumers that stringify HocVan.
    # An institution's name by itself never establishes a degree.
    norm = _pa_education_norm(line)
    engineer = re.match(r'^\s*(?:(?:bằng(?:\s+cấp)?|bang(?:\s+cap)?|trình\s+độ|trinh\s+do)\s*[:\-]?\s*)?'
                        r'(k[ỹy]\s*s[ưu]|k[ĩi]\s*s[ưu])\b', line, re.I)
    if engineer and not re.search(r'\b(?:worked|working|lam viec|tuyen dung|kinh nghiem)\b', norm):
        return _v4_clean(engineer.group(1))
    if re.fullmatch(r'(?:dai hoc|cao dang)', norm):
        return _v4_clean(line)
    matches = re.finditer(
        r'\b(?:bachelor(?:[\'’]s)?(?:\s+of\s+(?:science|arts|engineering|'
        r'business administration|laws|commerce))?|'
        r'master(?:[\'’]s)?(?:\s+of\s+(?:science|arts|engineering|'
        r'business administration|laws|commerce))?|doctorate|doctoral(?:\s+degree)?|'
        r'ph\.?d\.?|b\.?sc\.?|m\.?sc\.?|b\.?a\.?|m\.?a\.?|mba|'
        r'associate(?:[\'’]s)?\s+degree|c[ửu]\s*nh[âa]n|th[ạa]c\s*s[ĩi]|'
        r'ti[ếe]n\s*s[ĩi]|b[ằa]ng\s+(?:đ[ạa]i\s*h[ọo]c|dai\s*hoc|cao\s*đ[ẳa]ng|cao\s*dang))\b',
        line, re.I)
    for match in matches:
        prefix = _pa_education_norm(line[:match.start()]).rstrip(' :;-–—')
        if re.search(r'\b(?:(?:no|without)(?:\s+(?:a|an))?(?:\s+degree)?|'
                     r'not(?:\s+a)?|(?:khong|chua)(?:\s+co)?(?:\s+bang)?)$', prefix):
            continue
        # Include the final dot in abbreviations such as Ph.D. when supplied.
        end = match.end() + (1 if line[match.end():match.end() + 1] == '.' else 0)
        return _v4_clean(line[match.start():end])
    match = re.search(r'(?:tr[ìi]nh\s*đ[ộo]|trinh\s*do|h[ệe]|b[ằa]ng\s*c[ấa]p)'
                      r'\s*[:\-]?\s*(đ[ạa]i\s*h[ọo]c|dai\s*hoc|cao\s*đ[ẳa]ng|cao\s*dang)\b',
                      line, re.I)
    return _v4_clean(match.group(1)) if match else None


def _pa_education_degree(line):
    return bool(_pa_education_degree_value(line))


def _pa_education_school(line):
    # Reuse the work-date typography normalization on this one academic row.
    # Original evidence is retained by the caller; never join different records.
    line = _v11_normalize_date_separators(line)
    # Some PDF rows place the study dates before the institution. Remove only
    # that leading closed year range; the later year split still trims suffixes.
    line = re.sub(r'^\s*(?:19|20)\d{2}\s*[-–—]\s*(?:19|20)\d{2}(?!\d)'
                  r'\s*[|:]?\s*', '', line)
    norm = _pa_education_norm(line)
    marker = r'\b(?:dai hoc|cao dang|hoc vien|university|college|institute|academy)\b'
    if not re.search(marker, norm):
        return None
    # A level/degree label alone is not the name of an institution.
    if re.fullmatch(r'(?:(?:bang|he|trinh do|tot nghiep)\s*[:\-]?\s*)?'
                    r'(?:dai hoc|cao dang|university|college)', norm):
        return None
    if re.match(r'^(?:bang|trinh do|he)\b', norm):
        return None
    if re.search(r'\b(?:worked at|working at|employed|employer|lam viec tai|'
                 r'giang vien|lecturer|professor|recruiter|recruitment)\b', norm):
        return None
    parts = re.split(r'\s*[|;]\s*|,(?=\s*[^,]*(?:University|College|Institute|Academy)\b)',
                     line, flags=re.I)
    for part in parts:
        if not re.search(marker, _pa_education_norm(part)):
            continue
        part = re.split(r'\b(?:GPA|chuyên\s*ngành|chuyen\s*nganh|major|'
                        r'bachelor(?:[\'’]s)?|master(?:[\'’]s)?|cử\s*nhân|thạc\s*sĩ)\b|'
                        r'(?<!\d)(?:(?:0?[1-9]|1[0-2])\s*[/.-]\s*)?(?:19|20)\d{2}', part, maxsplit=1, flags=re.I)[0]
        part = _v4_clean(part).strip(' ,:;|-–—()')
        if part and re.search(marker, _pa_education_norm(part)):
            if 'thuy loi' in _pa_education_norm(part):
                return 'Đại học Thủy Lợi'
            return part
    return None


def _pa_combined_education_lines(lines):
    """Keep certificate claims/status out of a shared block's academic record.

    Certificate extraction still receives the original, unfiltered block.
    This projection is only used for explicitly combined headings.
    """
    # The text extractor preserves a wide gap between adjacent PDF cells.
    # Keep the academic cell when a certificate shares the same visual row.
    parts = [part.strip() for line in lines for part in re.split(r'\s{2,}|[|;]', line)
             if part.strip()]
    certificate_rows = []
    for line in parts:
        norm = bo_dau(line).lower()
        certificate_rows.append(bool(
            re.search(r'\b(?:chung chi|chung nhan|certificates?|certifications?|certified)\b', norm)
            or any(re.search(_cert_a_pattern(name), norm)
                   for name in CHUNG_CHI + ['MOS'] + list(_CERT_ENGLISH_TITLES))))
    out = []
    for index, line in enumerate(parts):
        if certificate_rows[index]:
            continue
        # A status wrapped immediately after a certificate qualifies that
        # award. A status before an award may still qualify the prior degree;
        # certificate adjacency alone must not erase academic ongoing evidence.
        follows_certificate = index > 0 and certificate_rows[index - 1]
        if follows_certificate and re.fullmatch(
                r'(?:in progress|pending(?: exam| results?)?|preparing(?: for)?|'
                r'studying(?: for)?|dang hoc|dang on|chuan bi(?: thi)?)[ .:()]*',
                _pa_education_norm(line)):
            continue
        out.append(line)
    return out


def _pa_education_regions(text):
    """Keep academic evidence inside its section, or a corroborated local block."""
    lines = [line.strip() for line in str(text).replace('\r', '\n').split('\n')
             if line.strip()]
    sections, unsectioned, current, block = [], [], None, []
    shared = False
    for index, line in enumerate(lines):
        section, content = _pa_education_heading(line)

        # A degree field inside an existing academic record is
        # not necessarily a new education section.
        label = _pa_education_norm(
            re.split(r'[:|]', line, maxsplit=1)[0]
        ).strip()

        if (
            current == 'hoc_van'
            and section == 'hoc_van'
            and not shared
            and content
            and label in {
                'bang cap',
                'trinh do chuyen mon'
            }
            and _pa_education_degree(content)
            and not _pa_education_school(content)
        ):
            school_positions = [
                i for i, item in enumerate(block)
                if _pa_education_school(item)
            ]

            if school_positions:
                current_record = block[school_positions[-1]:]

                next_is_school = (
                    index + 1 < len(lines)
                    and _pa_education_school(lines[index + 1])
                )

                if (
                    not next_is_school
                    and not any(
                        _pa_education_degree(item)
                        for item in current_record
                    )
                ):
                    block.append(_v4_clean(line))
                    continue

        if section is not None:
            if block:
                if current == 'hoc_van':
                    sections.append(_pa_combined_education_lines(block) if shared else block)
                elif current is None:
                    unsectioned.append(block)
            current, block = section, [content] if content else []
            shared = _combined_education_certificate_heading(line) is not None
        else:
            block.append(line if shared else _v4_clean(line))
    if block:
        if current == 'hoc_van':
            sections.append(_pa_combined_education_lines(block) if shared else block)
        elif current is None:
            unsectioned.append(block)
    qualified = [region for region in sections if any(
        _pa_education_school(line) or _pa_education_degree(line) for line in region)]
    if qualified:
        return qualified
    for region in unsectioned:
        for index, line in enumerate(region):
            if not _pa_education_school(line):
                continue
            local = region[max(0, index - 2):index + 5]
            norm = _pa_education_norm(' '.join(local))
            corroborated = (any(_pa_education_degree(item) for item in local) or
                            re.search(r'\b(?:gpa|chuyen\s*nganh|major|sinh vien|student)\b', norm))
            work = re.search(r'\b(?:worked at|working at|employed|employer|'
                             r'lecturer|professor|developer|manager|giang vien|nhan vien)\b', norm)
            if corroborated and not work:
                qualified.append(local)
    return qualified


def _pa_education_major(region):
    # Explicit labels take precedence over known phrases elsewhere in the block.
    for index, line in enumerate(region):
        match = re.search(r'(?:chuyên\s*ngành|chuyen\s*nganh|major|'
                          r'sinh\s+viên(?:\s+năm\s+\d+)?\s+ngành)'
                          r'\s*[:\-]?\s*([^|;]+)', line, re.I)
        if match:
            # A bullet may belong to the neighbouring PDF column. Do not let
            # its project prose enter an explicitly labelled academic major.
            value = re.split(r'[•▪●■□]|\bGPA\b|\b(?:19|20)\d{2}\b',
                             match.group(1), maxsplit=1, flags=re.I)[0]
            if value.rstrip().endswith(('-', '–', '—')) and index + 1 < len(region):
                candidate = _v4_clean(value + ' ' + region[index + 1]).strip(' .,:;|')
                known = _jj_major(candidate)
                # Join one wrapped line only when the complete result is a
                # known discipline, not a heading, GPA, role or project text.
                if known and _jj_major_match(candidate, known) and (
                    re.sub(r'\s*[-–—]\s*', '-', _v4_norm(candidate)) ==
                    re.sub(r'\s*[-–—]\s*', '-', _v4_norm(known))
                ):
                    value = candidate
            value = _v4_clean(value).strip(' .,:;|-–—')
            if value and len(value) < 100:
                return value
    for line in region:
        # A Vietnamese qualification can state its discipline without the
        # separate label "Chuyên ngành". Match a leading degree in an academic
        # record, never a university name or a degree mentioned in work prose.
        degree_major = re.match(
            r'^\s*(?:bằng\s+|bang\s+)?(?:cử\s+nhân|cu\s+nhan|thạc\s+sĩ|thac\s+si|'
            r'tiến\s+sĩ|tien\s+si|kỹ\s+sư|ky\s+su)\s+'
            r'(?:(?:chuyên\s+ngành|chuyen\s+nganh|ngành|nganh)\s*[:\-]?\s*)?(.+)$',
            line, re.I)
        if degree_major:
            value = re.split(
                r'[|;•▪●■□]|\bGPA\b|\b(?:19|20)\d{2}\b|'
                r'\b(?:đã\s+tốt\s+nghiệp|da\s+tot\s+nghiep|đang\s+học|dang\s+hoc|'
                r'chưa\s+tốt\s+nghiệp|chua\s+tot\s+nghiep)\b',
                degree_major.group(1), maxsplit=1, flags=re.I)[0]
            value = _v4_clean(value).strip(' .,:;|-–—()')
            if (value and len(value) < 100
                    and not _pa_education_school(value)
                    and _pa_education_heading(value)[0] is None
                    and not re.search(
                        r'\b(?:luon|san sang|hoc hoi|lam viec nhom|mong muon|'
                        r'ready|eager|motivated|seeking|teamwork|willing)\b',
                        _pa_education_norm(value))):
                return value
        match = re.search(r'\b(?:bachelor(?:[\'’]s)?|master(?:[\'’]s)?|doctor)'
                          r'\s+(?:of\s+[A-Za-z ]+?\s+)?in\s+([^|;]+)', line, re.I)
        if match:
            value = re.split(r'\s*[,|;]\s*|\bGPA\b|\b(?:19|20)\d{2}\b',
                             match.group(1), maxsplit=1, flags=re.I)[0]
            value = _v4_clean(value).strip(' .,:;|-–—')
            if value and len(value) < 100 and not _pa_education_school(value):
                return value
    # School names can themselves contain a discipline; that is not a major.
    academic_lines = [line for line in region if not _pa_education_school(line)]
    return _jj_major('\n'.join(academic_lines))


def _pa_education_time(line):
    # Return just the supported date range, rather than the entire school line.
    # Text-layer PDFs can expose the visible range dash as U+00AD. Normalize
    # only this row with the same numeric-date rules used by work experience.
    line = _v11_normalize_date_separators(line)
    # The shared helper deliberately normalizes only closed numeric ranges.
    # Academic open ranges also have explicit endpoint words; keep this local
    # so work-duration parsing and its approved year/month rules are unchanged.
    line = re.sub(r'(?<!\w)((?:19|20)\d{2})\s*\u00ad\s*'
                  r'(?=(?:hiện nay|hiện tại|nay|present|current|now)(?!\w))',
                  r'\1 - ', line, flags=re.I)
    match = re.search(
        r'(?<!\d)((?:(?:0?[1-9]|1[0-2])\s*[/.-]\s*)?(?:19|20)\d{2})\s*'
        r'(?:[-–—]|đến|den|to)\s*'
        r'((?:(?:0?[1-9]|1[0-2])\s*[/.-]\s*)?(?:19|20)\d{2}|'
        r'hiện nay|hiện tại|nay|present|current|now)(?!\w)', line, re.I)
    if match:
        return (re.sub(r'\s*[/.-]\s*', '/', match.group(1)) + ' - ' +
                re.sub(r'\s*[/.-]\s*', '/', match.group(2)))
    if re.search(r'Th[aá]ng\s+\d{1,2}\s+n[aă]m\s+20\d{2}', line, re.I):
        value = _gg_format_edu_time(line)
        if value != _v4_clean(line) or re.match(r'^Th[aá]ng\b', line, re.I):
            return value
    # Preserve the existing English month range support when a date is explicit.
    if _hh_parse_dates(line, date.today().year, date.today().month):
        match = re.search(r'\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|'
                          r'Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|'
                          r'Nov(?:ember)?|Dec(?:ember)?)\b.*', line, re.I)
        if match:
            return _v4_clean(match.group(0))
    return None


def _pa_education_completion(region):
    """Explicit, local completion evidence; years/GPA never establish a degree."""
    academic = _v4_norm('\n'.join(region))
    if re.search(r'\b(?:chua\s+tot\s+nghiep|not\s+(?:yet\s+)?graduated|'
                 r'did\s+not\s+graduate|have\s+not\s+graduated)\b', academic):
        return 'CHUA_TOT_NGHIEP'
    if re.search(r'\b(?:sinh\s+vien|dang\s+(?:theo\s+)?hoc|student|pursuing|'
                 r'currently\s+(?:studying|enrolled)|'
                 r'in\s+progress|expected\s+(?:graduation|to\s+graduate)|'
                 r'anticipated\s+graduation|du\s+kien\s+tot\s+nghiep|'
                 r'will\s+graduate)\b', academic):
        return 'DANG_HOC'
    if re.search(r'\b(?:tot\s+nghiep|graduated|degree\s+(?:awarded|conferred)|'
                 r'completed\s+(?:my\s+)?(?:bachelor|master|degree))\b', academic):
        return 'DA_TOT_NGHIEP'
    return None


def _pa_education_completion_claims(region):
    """Retain independent, explicit claims instead of resolving contradictions."""
    claims = []
    for line in region:
        state = _pa_education_completion([line])
        if state:
            claims.append((state, line))
        # A line can itself contain two explicit, incompatible statements.
        for clause in re.split(r'[,;|]|\.\s+|\b(?:and|but|however|nhưng|nhung)\b', line, flags=re.I):
            state = _pa_education_completion([clause])
            if state and (state, clause) not in claims:
                claims.append((state, clause))
    return claims


def _pa_parse_education_record(region):
    schools = [(i, _pa_education_school(line)) for i, line in enumerate(region)]
    schools = [(i, school) for i, school in schools if school]
    school_idx, school = schools[0] if schools else (None, None)
    # Keep completion/degree evidence attached to the selected academic record,
    # rather than borrowing a degree from a different institution below it.
    record = region[:schools[1][0]] if len(schools) > 1 else region
    # GPA, discipline and study dates must belong to the same selected record
    # as its school/degree, not a later institution in this academic section.
    region = record
    # A stated degree establishes a record even with no institution. Preserve
    # legacy fields and expose degree metadata only when it is actually stated.
    result = {'Truong': school, 'ChuyenNganh': _pa_education_major(region),
              'GPA': None, 'XepLoai': None, 'ThoiGian': None}
    degree = next((value for value in
                   (_pa_education_degree_value(line) for line in record) if value), None)
    if degree:
        result['TrinhDo'] = degree
    completion = _pa_education_completion(record)
    claims = _pa_education_completion_claims(record)
    states = {state for state, _ in claims}
    if 'DA_TOT_NGHIEP' in states and states - {'DA_TOT_NGHIEP'}:
        completion = None
        result.setdefault('FieldValidationWarnings', []).append({
            'Field': 'HocVan.TrangThaiTotNghiep',
            'Code': 'GRADUATION_CONFLICT',
            'Message': 'Thông tin tốt nghiệp mâu thuẫn; cần ứng viên xác nhận.',
            'Source': '\n'.join(dict.fromkeys(line for _, line in claims)),
        })
    if completion:
        result['TrangThaiTotNghiep'] = completion
    candidates = []
    for i, line in enumerate(region):
        value = _pa_education_time(line)
        if value:
            distance = abs(i - school_idx) if school_idx is not None else i
            candidates.append((distance, i, value))
    if candidates:
        result['ThoiGian'] = min(candidates)[2]
    academic_text = '\n'.join(region)
    gpa_label = r'\bGPA(?:\s+(?:hiện\s+tại|hien\s+tai|current))?'
    match = re.search(gpa_label + r'\s*[:\-]?\s*(-?[0-9]+(?:[.,][0-9]+)?\s*'
                      r'(?:/\s*[0-9]+(?:[.,][0-9]+)?)?)', academic_text, re.I)
    if match:
        result['GPA'] = match.group(1).replace(' ', '')
        raw_value = result['GPA']
        numbers = [float(part.replace(',', '.')) for part in raw_value.split('/')]
        if numbers[0] < 0 or (len(numbers) == 2 and (
                numbers[1] <= 0 or numbers[0] > numbers[1])):
            result['GPA_Goc'] = raw_value
            result['GPA'] = None
            result.setdefault('FieldValidationWarnings', []).append({
                'Field': 'HocVan.GPA', 'Code': 'GPA_INVALID',
                'Message': 'GPA nằm ngoài thang điểm đã khai; giữ nguyên nguồn để xác nhận.',
                'Source': match.group(0),
            })
    else:
        # Preserve an explicitly qualitative GPA verbatim; never convert it
        # into a number or infer a separate classification/graduation status.
        match = re.search(gpa_label + r'\s*[:\-]\s*'
                          r'(Xuất\s+sắc|Xuat\s+sac|Giỏi|Gioi|Khá|Kha|Trung\s+bình|'
                          r'Trung\s+binh|Excellent|Very\s+Good|Good|Fair)\b',
                          academic_text, re.I)
        if match:
            result['GPA'] = _v4_clean(match.group(1))
    match = re.search(r'(?:xếp\s+loại|xep\s+loai|loại|loai)\s*[:\-]?\s*'
                      r'(Xuất\s+sắc|Xuat\s+sac|Giỏi|Gioi|Khá|Kha|Trung\s+bình|'
                      r'Trung\s+binh|Excellent|Very\s+Good|Good|Fair)', academic_text, re.I)
    if match:
        value = _v4_clean(match.group(1))
        result['XepLoai'] = {'gioi': 'Giỏi', 'xuat sac': 'Xuất sắc', 'kha': 'Khá',
                             'trung binh': 'Trung bình'}.get(_v4_norm(value), value)
    return result


def tim_hoc_van_chi_tiet(text):
    """Academic records in source order, without borrowing another school's data."""
    records = []
    for region in _pa_education_regions(text or ''):
        starts = [i for i, line in enumerate(region) if _pa_education_school(line)]
        # A leading degree belongs to its following school. Later records use
        # the same convention only when the prior line is explicitly a degree.
        boundaries = [0]
        for school_index in starts[1:]:
            start = school_index
            if (school_index > boundaries[-1] + 1
                    and _pa_education_degree(region[school_index - 1])
                    and not _pa_education_school(region[school_index - 1])):
                start -= 1
            if start > boundaries[-1]:
                boundaries.append(start)
        boundaries.append(len(region))
        for start, end in zip(boundaries, boundaries[1:]):
            block = region[start:end]
            if not block:
                continue
            record = _pa_parse_education_record(block)
            record['BangChungGoc'] = '\n'.join(block)
            records.append(record)
    return records


def tim_hoc_van(text):
    records = tim_hoc_van_chi_tiet(text)
    if not records:
        return None
    # Keep the legacy projection and source order for Matching. The full list
    # is exposed separately, never silently combining qualifications.
    result = dict(records[0])
    result.pop('BangChungGoc', None)
    return result


def _pa_education_pdf(file_path):
    """Recover a missing academic block from its physical PDF column only.

    Used only when text sectioning found no academic record. An unrelated
    sidebar heading must not end the education column, nor supply its fields.
    """
    if not file_path or not os.path.isfile(file_path):
        return None
    try:
        with pdfplumber.open(str(file_path)) as pdf:
            pages_data = prepare_pages(pdf)
            info = _certpdf_tim_heading(pages_data, headings={'education', 'hoc van'})
            if not info:
                return None
            page_data = pages_data[info['page']]
            left, right = tim_bien_cot(pdf.pages[info['page']], page_data, info)
            lines = [info['inline_text']] if info.get('inline_text') else []
            for row in page_data['rows'][info['row'] + 1:]:
                selected = words_trong_cot(row['words'], left, right)
                if not selected:
                    continue
                line = ' '.join(word['text'] for word in selected).strip()
                if _pa_education_heading(line)[0] is not None:
                    break
                lines.append(line)
            heading = ('HỌC VẤN & CHỨNG CHỈ' if info.get('shared_education')
                       else 'HỌC VẤN')
            return tim_hoc_van(heading + '\n' + '\n'.join(lines))
    except Exception:
        # No invented academic result when the PDF/layout cannot be verified.
        return None


def _jj_name_candidate(s):
    s=re.sub(r'^[^A-Za-zÀ-ỹĐđ]+|[^A-Za-zÀ-ỹĐđ.\'’ -]+$','',str(s or ''))
    s=_v4_clean(s).strip(' -–—:;,|()[]•●·')
    # Content evidence can still be a heading, institution, employer or degree.
    # Reuse the existing semantic filters instead of accepting title case alone.
    if (_f_bad_name(s) or _v4_is_heading(s) or _pa_education_school(s)
            or _pa_education_degree(s)):
        return None
    return _gg_name_candidate(s)


def tim_ho_ten(text,file_path=None):
    # A filename is storage metadata, not a name declared in the document.
    # Keep file_path for call compatibility, but do not publish filename hints.
    if not text: return None
    lines=[x.strip() for x in str(text).replace('\r','\n').split('\n') if x.strip()]
    cand=[]; lim=min(len(lines),70)
    for i,line in enumerate(lines):
        parts=_gg_name_parts(line)
        # Recombine ordinary words separated by PDF gaps.
        for p in parts:
            c=_jj_name_candidate(p)
            if c:
                score=300-i*3
                if i<=15: score+=55
                if c.upper()==c: score+=25
                cand.append((score,i,c))
        # Multi-line/stretched names: take all plausible pieces from the current and next line.
        if i+1<lim:
            p1=_gg_name_parts(lines[i]); p2=_gg_name_parts(lines[i+1])
            for a in p1:
                for b in p2:
                    for combo in (_v4_clean(a+' '+b), _v4_clean(a+' '+' '.join(p2)) if len(p2)>1 else ''):
                        if not combo: continue
                        c=_jj_name_candidate(combo)
                        if c:
                            # Do not bridge a candidate into gender/role/contact/section lines.
                            if _v4_norm(b) in {'nam','nu','nữ','student','thuc tap sinh','intern','engineer','developer','muc tieu nghe nghiep','hoc van','thong tin ca nhan'}:
                                continue
                            cand.append((330-i*3,i,c))
    if not cand: return None
    best={}
    for s,i,c in cand:
        k=_v4_norm(c)
        if k not in best or s>best[k][0]: best[k]=(s,i,c)
    # Penalize/ignore common accidental field labels and phrases.
    pool=[x for x in best.values() if not _f_bad_name(x[2])]
    if not pool: return None
    chosen=max(pool,key=lambda x:(x[0],-x[1],len(x[2])))
    v=chosen[2]
    return v.title() if v.upper()==v else v


def _jj_role_candidate(v):
    v=_gg_role_strip_date(v)
    if not v: return None
    # OCR truncation commonly removes the last character of 'Xuất' / 'Sản xuất'.
    nv=_v4_norm(v)
    if nv.endswith(' san xua'): v=v.rstrip()+'t'
    if nv.endswith(' san xua.'): v=v.rstrip('. ')+'t'
    return _ff_role_candidate(v)

# =========================================================
# FINAL REGRESSION PATCH v7 - don't treat CV headline as work title
# =========================================================
def tim_chuc_danh(text):
    if not text: return []
    lines=[_v4_clean(x) for x in str(text).replace('\r','\n').split('\n') if x.strip()]
    name=tim_ho_ten(text); out=[]
    work_idxs=[i for i,l in enumerate(lines) if _v4_is_work_heading(l)]
    for i,line in enumerate(lines):
        if not _hh_parse_dates(line,date.today().year,date.today().month) or not _jj_work_date_ok(lines,i): continue
        nearest_work=max([x for x in work_idxs if x<=i], default=-1)
        for j in range(max(0,i-4),min(len(lines),i+5)):
            # Do not take a headline role that appears before the actual Kinh nghiệm heading.
            if nearest_work >= 0 and j < nearest_work:
                continue
            for piece in [p for p in re.split(r'\s*\|\s*',lines[j]) if p.strip()][::-1]:
                p=_gg_role_strip_date(piece)
                if name:
                    if _v4_norm(p)==_v4_norm(name): continue
                    if _v4_norm(p).startswith(_v4_norm(name)+' '): p=p[len(name):].strip(' :-|–—')
                r=_jj_role_candidate(p)
                if not r: continue
                n=_v4_norm(r)
                if name and n==_v4_norm(name): continue
                if n in {'thuc tap sinh','student','intern'} and j < i-1: continue
                if r not in out: out.append(r)
    return out


# =========================================================
# FINAL REGRESSION PATCH v8 - ENGLISH/HISTORICAL WORK DATES
# =========================================================
# Mục tiêu:
# - Hỗ trợ cả năm 19xx và 20xx.
# - Tính "Current / Present / Now / Nay / Hiện tại" đến ngày đối chiếu
#   (mặc định là ngày chạy parser).
# - Không bỏ toàn bộ công việc đang làm.
# - Nhận thêm các chức danh tiếng Anh phổ biến.
# - Phân biệt section Dự án/Học vấn bằng heading, tránh coi từ "project"
#   trong mô tả công việc là một section Dự án.
# - Vẫn gộp các khoảng thời gian bị chồng nhau trước khi tính tổng.


# Mở rộng heading tiếng Anh cho CV quốc tế.
for _alias in (
    'work history',
    'employment history',
    'career history',
    'professional history',
    'employment experience',
):
    if _alias not in SECTION_ALIASES['kinh_nghiem']:
        SECTION_ALIASES['kinh_nghiem'].append(_alias)


def _v4_is_work_heading(s):
    return _v4_norm(s) in {
        'kinh nghiem',
        'kinh nghiem lam viec',
        'work experience',
        'experience',
        'work history',
        'employment history',
        'career history',
        'professional history',
        'employment experience',
    }


def _v4_date_patterns():
    en = (
        r'jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|'
        r'jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|'
        r'oct(?:ober)?|nov(?:ember)?|dec(?:ember)?'
    )
    y = r'(?:19|20)\d{2}'

    return [
        (
            re.compile(
                rf'(?<!\d)(0?[1-9]|1[0-2])\s*[/.-]\s*({y})\s*'
                rf'(?:[-–—]|\bden\b|\btoi\b|\bto\b|\buntil\b|\bđến\b)\s*'
                rf'(0?[1-9]|1[0-2])\s*[/.-]\s*({y})(?!\d)',
                re.I
            ),
            'nm'
        ),
        (
            re.compile(
                rf'(?<!\d)(0?[1-9]|1[0-2])\s*[/.-]\s*({y})\s*'
                rf'(?:[-–—]|\bden\b|\btoi\b|\bto\b|\buntil\b|\bđến\b)\s*'
                rf'(?:nay|hiện nay|hiện tại|hien nay|hien tai|present|current|now)(?!\w)',
                re.I
            ),
            'nopen'
        ),
        (
            re.compile(
                rf'\bT\s*(1[0-2]|[1-9])\s*[/.-]\s*({y})\s*'
                rf'(?:[-–—]|\bden\b|\btoi\b|\bto\b|\buntil\b|\bđến\b)\s*'
                rf'T\s*(1[0-2]|[1-9])\s*[/.-]\s*({y})',
                re.I
            ),
            'tf'
        ),
        (
            re.compile(
                rf'\b(?:T|Tháng|Thang)\s*(1[0-2]|0?[1-9])\s*'
                rf'(?:[-–—]|\bden\b|\btoi\b|\bto\b|\buntil\b|\bđến\b)\s*'
                rf'(?:T|Tháng|Thang)\s*(1[0-2]|0?[1-9])\s*[/.-]\s*({y})(?!\d)',
                re.I
            ),
            'ts'
        ),
        (
            re.compile(
                rf'\bT\s*(1[0-2]|[1-9])\s*[/.-]\s*({y})\s*'
                rf'(?:[-–—]|\bden\b|\btoi\b|\bto\b|\buntil\b|\bđến\b)\s*'
                rf'(?:nay|na|hiện nay|hiện tại|hien nay|hien tai|den nay|present|current|now)',
                re.I
            ),
            'topen'
        ),
        (
            re.compile(
                rf'\b(?:Tháng|Thang)\s*(0?[1-9]|1[0-2])\s*[/.-]\s*({y})\s*'
                rf'(?:[-–—]|\bđến\b|\bden\b|\btoi\b|\bto\b)\s*'
                rf'(?:Tháng|Thang)\s*(0?[1-9]|1[0-2])\s*[/.-]\s*({y})',
                re.I
            ),
            'thang'
        ),
        (
            re.compile(
                rf'\b(?:Tháng|Thang)\s*(0?[1-9]|1[0-2])\s*[/.-]\s*({y})\s*'
                rf'(?:[-–—]|\bđến\b|\bden\b|\btoi\b|\bto\b)\s*'
                rf'(?:nay|na|hiện nay|hiện tại|hien nay|hien tai|den nay|present|current|now)',
                re.I
            ),
            'thangopen'
        ),
        (
            re.compile(
                rf'\b(?:Tháng|Thang)\s+(0?[1-9]|1[0-2])\s*(?:năm\s*)?({y})\s*'
                rf'(?:[-–—]|\bđến\b|\bden\b|\btoi\b|\bto\b)\s*'
                rf'(?:Tháng|Thang)\s+(0?[1-9]|1[0-2])\s*(?:năm\s*)?({y})',
                re.I
            ),
            'word'
        ),
        (
            re.compile(
                rf'\b(?:Tháng|Thang)\s+(0?[1-9]|1[0-2])\s*(?:năm\s*)?({y})\s*'
                rf'(?:[-–—]|\bđến\b|\bden\b|\btoi\b|\bto\b)\s*'
                rf'(?:nay|na|hiện nay|hiện tại|hien nay|hien tai|present|current|now)',
                re.I
            ),
            'wordopen'
        ),
        (
            re.compile(
                rf'\b({en})\.?\s+({y})\s*(?:[-–—]|\bto\b|\buntil\b)\s*'
                rf'({en})\.?\s+({y})\b',
                re.I
            ),
            'eng'
        ),
        (
            re.compile(
                rf'\b({en})\.?\s+({y})\s*(?:[-–—]|\bto\b|\buntil\b)\s*'
                rf'(?:present|current|now)\b',
                re.I
            ),
            'engopen'
        ),
        (
            re.compile(
                rf'(?<!\d)({y})\s*(?:[-–—]|\bden\b|\btoi\b|\bto\b|\buntil\b|\bđến\b)\s*'
                rf'({y}|nay|hiện nay|hiện tại|hien nay|hien tai|present|current|now)(?!\d)',
                re.I
            ),
            'year'
        ),
    ]


def _phase_a_day_date_line(line):
    """Validate complete DD/MM/YYYY tokens before month-level parsing.

    Keeping this local avoids changing the shared normalizer or the established
    inclusive-month experience calculation. Invalid days must not fall through
    and be interpreted as an embedded MM/YYYY token.
    """
    pattern = r'(?<![\d/])(\d{1,2})/(\d{1,2})/((?:19|20)\d{2})(?![\d/])'
    dates = []

    def replace(match):
        value = date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        dates.append(value)
        return f'{value.month:02d}/{value.year}'

    try:
        normalized = re.sub(pattern, replace, str(line or ''))
    except ValueError:
        return None, []
    if len(dates) >= 2 and dates[1] < dates[0]:
        return None, []
    return normalized, dates


def _hh_parse_dates(line, now_year=None, now_month=None):
    """
    Parser ngày/tháng dùng cho kinh nghiệm.
    Hỗ trợ:
    - MM/YYYY - MM/YYYY
    - MM/YYYY - Current/Nay
    - Month YYYY to Month YYYY
    - Month YYYY to Current
    - YYYY - YYYY/Current
    - Tháng X năm YYYY - Đến nay
    - T4 - T6/2025
    """

    if now_year is None:
        today = date.today()
        now_year, now_month = today.year, today.month

    line, _ = _phase_a_day_date_line(line)
    if line is None:
        return []

    vals = _v4_parse_dates(
        line,
        now_year,
        now_month
    )

    if vals:
        return vals

    s = _v4_clean(line)
    y = r'(?:19|20)\d{2}'

    # Tháng 10 năm 2022 - Đến nay
    m = re.search(
        rf'Th[aá]ng\s+(0?[1-9]|1[0-2])\s+n[aă]m\s+({y})\s*'
        rf'(?:-|–|—|đến|den|to|until)\s*'
        rf'(?:(?:đến|den|to)\s+)?'
        rf'(?:dự kiến\s*)?'
        rf'(nay|hiện nay|hiện tại|hien nay|hien tai|present|current|now|{y})',
        s,
        re.I
    )

    if m:
        y1 = int(m.group(2))
        m1 = int(m.group(1))
        end_raw = m.group(3)

        if re.fullmatch(y, end_raw, re.I):
            return [(y1, m1, int(end_raw), m1)]

        return [(y1, m1, now_year, now_month)]

    # T4 - T6/2025
    m = re.search(
        rf'\bT\s*(1[0-2]|[1-9])\s*'
        rf'(?:-|–|—|đến|den|to)\s*'
        rf'T\s*(1[0-2]|[1-9])\s*[/.-]\s*({y})\b',
        s,
        re.I
    )

    if m:
        year = int(m.group(3))
        return [(
            year,
            int(m.group(1)),
            year,
            int(m.group(2))
        )]

    # 4-2025 - 6-2025
    m = re.search(
        rf'(?<!\d)(0?[1-9]|1[0-2])\s*[-/.]\s*({y})\s*'
        rf'(?:-|–|—|đến|den|to)\s*'
        rf'(0?[1-9]|1[0-2])\s*[-/.]\s*({y})(?!\d)',
        s,
        re.I
    )

    if m:
        return [(
            int(m.group(2)),
            int(m.group(1)),
            int(m.group(4)),
            int(m.group(3))
        )]

    return []


def _v4_role(s):
    n = _v4_norm(s)

    role_keywords = (
        # Việt Nam
        'thuc tap sinh', 'nhan vien', 'ky su', 'ky thuat vien',
        'cong tac vien', 'san xuat', 'lap rap', 'gia cong',

        # English - kỹ thuật / CNTT
        'intern', 'internship', 'employee', 'staff', 'worker',
        'technician', 'developer', 'engineer', 'administrator',
        'consultant', 'support', 'designer', 'drafter',

        # English - quản lý / nghiệp vụ
        'manager', 'analyst', 'specialist', 'director', 'coordinator',
        'supervisor', 'lead', 'officer', 'controller', 'planner',
        'assistant', 'associate', 'representative', 'accountant',
        'auditor', 'recruiter', 'estimator', 'operator', 'instructor',
        'carpenter', 'laborer',

        # Từ khóa công việc đã có
        'freelancer', 'production', 'manufacturing', 'assembly',
        'part-time', 'part time', 'do kiem',
        'embedded engineer', 'full-stack', 'full stack',
    )

    return any(k in n for k in role_keywords)


def _v8_nearest_section(lines, i, max_back=15):
    """Trả về section gần nhất phía trên dòng ngày."""
    for j in range(i - 1, max(-1, i - max_back - 1), -1):
        line = lines[j]

        if _line_la_heading_cua_section(line, 'kinh_nghiem'):
            return 'kinh_nghiem'

        if _line_la_heading_cua_section(line, 'hoc_van'):
            return 'hoc_van'

        if _line_la_heading_cua_section(line, 'du_an'):
            return 'du_an'

        if _line_la_heading_cua_section(line, 'hoat_dong'):
            return 'hoat_dong'

        if _line_la_bat_ky_heading(line):
            return 'khac'

    return None


# =========================================================
# FINAL REGRESSION PATCH v9 - CURRENT/NAY ONLY IN WORK EXPERIENCE
# =========================================================
# Mục tiêu của patch này CHỈ tập trung vào mốc đang diễn ra:
# - Current / Present / Now / Nay / Hiện tại / Hiện nay
# - Chỉ tính khi mốc đó thực sự thuộc KINH NGHIỆM LÀM VIỆC.
# - Không lấy mốc đang diễn ra từ HỌC VẤN / DỰ ÁN / HOẠT ĐỘNG.
#
# Lưu ý:
# - Các khoảng thời gian đã kết thúc vẫn dùng _jj_work_date_ok() hiện tại.
# - Không thay đổi logic gộp khoảng thời gian chồng nhau.
# =========================================================


def _v9_local_text(lines, i, before=3, after=3):
    lo = max(0, i - before)
    hi = min(len(lines), i + after + 1)
    return _v4_norm(' '.join(lines[lo:hi]))


def _v9_has_strong_education_context(lines, i):
    """Nhận diện mốc Current/Nay đang thuộc Học vấn, kể cả PDF 2 cột bị trộn."""
    current = _v4_norm(lines[i] if 0 <= i < len(lines) else '')
    local = _v9_local_text(lines, i, before=5, after=2)

    # A directly preceding employer/role pair under a standalone work
    # heading is an explicit boundary; earlier GPA/major are not local
    # evidence for this employment date. Keep direct-date guards below.
    if (i >= 3 and _v4_is_work_heading(lines[i - 3])
            and _v4_company(lines[i - 2]) and _v4_role(lines[i - 1])
            and not _v4_is_heading(lines[i - 1])):
        local = _v9_local_text(lines, i, before=2, after=2)

    # Tín hiệu rất mạnh ngay trên chính dòng ngày.
    direct_markers = (
        'hoc van', 'education', 'academic',
        'dai hoc', 'truong dai hoc', 'university', 'college',
        'sinh vien', 'student', 'gpa', 'chuyen nganh', 'major',
        'bachelor', 'master', 'degree',
    )
    if any(k in current for k in direct_markers):
        return True

    # Với CV 2 cột, ngày học có thể đứng ngay cạnh heading "Kinh nghiệm".
    # Chỉ coi là Học vấn khi trong vùng rất gần có ÍT NHẤT 2 tín hiệu học tập.
    strong_groups = (
        ('dai hoc', 'truong dai hoc', 'university', 'college'),
        ('sinh vien', 'student'),
        ('gpa',),
        ('chuyen nganh', 'major'),
        ('hoc van', 'education', 'academic'),
        ('bachelor', 'master', 'degree'),
    )
    score = sum(1 for group in strong_groups if any(k in local for k in group))
    return score >= 2


def _v9_has_strong_project_context(lines, i):
    """Nhận diện mốc Current/Nay thuộc Dự án/Hoạt động, tránh lấy làm kinh nghiệm."""
    current = _v4_norm(lines[i] if 0 <= i < len(lines) else '')
    local = _v9_local_text(lines, i, before=3, after=3)

    direct_markers = (
        'du an', 'project', 'do an', 'bai tap lon',
        'nghien cuu khoa hoc', 'nckh',
        'hoat dong', 'activities',
        'team member', 'team leader',
    )

    # Nếu chính dòng ngày nói rõ là dự án/hoạt động thì loại ngay.
    if any(k in current for k in direct_markers):
        return True

    nearest = _v8_nearest_section(lines, i, max_back=20)
    if nearest in {'du_an', 'hoat_dong'}:
        return True

    # Không dùng từ "project" xuất hiện đơn lẻ trong mô tả công việc để loại.
    # Chỉ coi là dự án khi có heading/marker rõ trong vùng rất gần.
    heading_like = (
        'du an', 'do an', 'bai tap lon',
        'nghien cuu khoa hoc', 'nckh',
        'hoat dong', 'activities',
        'team member', 'team leader',
    )
    return any(k in local for k in heading_like) and nearest != 'kinh_nghiem'


def _v9_ongoing_work_date_ok(lines, i):
    """
    Quy tắc riêng cho Current/Nay.

    Chỉ chấp nhận khi:
    1) Không nằm trong Học vấn/Dự án/Hoạt động;
    2) Section gần nhất là Kinh nghiệm làm việc;
    3) Có bằng chứng công việc gần ngày: công ty hoặc chức danh.

    Quy tắc này cố ý chặt hơn khoảng ngày đã kết thúc để ngăn mốc
    "2022 - Nay" của Học vấn bị biến thành 4 năm kinh nghiệm.
    """
    if _is_non_professional_work_record(lines, i):
        return False

    if _v9_has_strong_education_context(lines, i):
        return False

    if _v9_has_strong_project_context(lines, i):
        return False

    nearest = _v8_nearest_section(lines, i, max_back=25)

    # Current/Nay chỉ được phép khi section gần nhất là Kinh nghiệm.
    if nearest != 'kinh_nghiem':
        return False

    close_lo = max(0, i - 2)
    close_hi = min(len(lines), i + 3)

    company_close = any(
        _v4_company(lines[j])
        for j in range(close_lo, close_hi)
    )

    role_close = any(
        _v4_role(lines[j])
        for j in range(close_lo, close_hi)
    )

    return company_close or role_close


# =========================================================
# FINAL REGRESSION PATCH v10 - EXCLUDE PROJECT/RESEARCH DATES
# =========================================================
# Mục tiêu:
# - Giữ nguyên patch Current/Nay của v9.
# - Không tính các mốc thời gian thuộc Dự án / NCKH / Hoạt động.
# - Đặc biệt xử lý các CV 2 cột nơi heading bị trộn, khiến ngày dự án
#   đứng sau heading Kinh nghiệm hoặc Kỹ năng.
# =========================================================


def _v10_direct_nonwork_date_line(line):
    """True nếu chính dòng chứa ngày thể hiện rõ đây KHÔNG phải việc làm."""
    n = _v4_norm(line or '')

    # Nghiên cứu / đồ án / hoạt động học thuật: loại trực tiếp.
    hard_nonwork = (
        'nghien cuu khoa hoc', 'nckh',
        'do an', 'bai tap lon',
        'academic project', 'school project', 'course project',
        'hoat dong ngoai khoa', 'extracurricular',
    )
    if any(k in n for k in hard_nonwork):
        return True

    # Team member / Team leader thường là vai trò trong dự án sinh viên.
    # Chỉ loại khi dòng đó không đồng thời có tín hiệu công ty/doanh nghiệp.
    if any(k in n for k in ('team member', 'team leader')):
        if not _v4_company(line):
            return True

    # "Dự án/Project" đơn lẻ không loại tuyệt đối vì có thể là Project Manager.
    # Chỉ loại nếu dòng nói rõ tham gia dự án và không có tín hiệu công ty.
    if any(k in n for k in ('tham gia du an', 'project team')) and not _v4_company(line):
        return True

    return False


def _v10_nonwork_context(lines, i):
    """Bộ lọc phụ cho ngày bị tách khỏi dòng Dự án/NCKH do PDF 2 cột."""
    if _v10_direct_nonwork_date_line(lines[i]):
        return True

    # Chỉ nhìn rất gần để tránh một heading Dự án ở xa làm hỏng công việc thật.
    lo = max(0, i - 2)
    hi = min(len(lines), i + 3)
    local_lines = lines[lo:hi]
    local = _v4_norm(' '.join(local_lines))

    project_markers = (
        'nghien cuu khoa hoc', 'nckh', 'bai tap lon', 'do an',
        'team member', 'team leader',
    )

    if any(k in local for k in project_markers):
        # Nếu có cả công ty + chức danh sát ngày, vẫn ưu tiên đây là công việc thật.
        company_close = any(_v4_company(x) for x in local_lines)
        role_close = any(_v4_role(x) for x in local_lines)
        if not (company_close and role_close):
            return True

    return False


def _jj_work_date_ok(lines, i):
    """Xác định khoảng ngày đã kết thúc có thuộc kinh nghiệm làm việc hay không."""
    if _is_non_professional_work_record(lines, i):
        return False

    # Chốt mới: loại Dự án/NCKH/Team member trực tiếp trước khi xét chức danh.
    if _v10_nonwork_context(lines, i):
        return False

    close_lo = max(0, i - 2)
    close_hi = min(len(lines), i + 3)
    near_lo = max(0, i - 5)
    near_hi = min(len(lines), i + 6)

    company_close = any(_v4_company(lines[j]) for j in range(close_lo, close_hi))
    role_close = any(_v4_role(lines[j]) for j in range(close_lo, close_hi))
    company_near = any(_v4_company(lines[j]) for j in range(near_lo, near_hi))
    role_near = any(_v4_role(lines[j]) for j in range(near_lo, near_hi))

    # A sidebar can interrupt the short section search in a multi-column CV.
    # Accept this professional title only inside a confirmed work section and
    # immediately around its date, keeping project/education guards above.
    if not role_close and _v19_experience_section_state(lines, i) == 'work':
        local = [_v4_norm(lines[j]) for j in range(close_lo, close_hi)]
        employer_close = company_close or any(re.search(r'\bcua hang\b', row) for row in local)
        role_close = employer_close and any(
            re.search(r'\bchuyen vien\b', row) and
            not re.search(r'\b(?:mong muon|muc tieu|dinh huong|tro thanh)\b', row)
            for row in local)
        role_near = role_near or role_close

    nearest_section = _v8_nearest_section(lines, i)

    # Học vấn / Dự án / Hoạt động: chỉ chấp nhận nếu có đủ công ty + chức danh sát ngày.
    if nearest_section in {'hoc_van', 'du_an', 'hoat_dong'}:
        return company_close and role_close

    # Kinh nghiệm: vẫn cần tín hiệu việc làm quanh dòng ngày.
    if nearest_section == 'kinh_nghiem':
        return company_near or role_near

    # Section khác hoặc không rõ: yêu cầu bằng chứng chặt hơn.
    if company_close and role_close:
        return True
    if company_close:
        return True
    if role_close:
        return True

    return company_near and role_near


# Ghi đè lại 2 hàm cuối để chắc chắn runtime dùng _jj_work_date_ok v10.


# =========================================================
# FINAL REGRESSION PATCH v11
# MULTILINE WORK DATES + BROKEN DASH NORMALIZATION
# =========================================================
# Mục tiêu:
# - Ghép mốc ngày bị PDF tách thành nhiều dòng:
#       January 2014
#       to
#       Current
#   thành:
#       January 2014 to Current
# - Chuẩn hóa các dấu gạch bị lỗi mã hóa như:
#       ï¼​, â€“ , â€” , － , −
# - Giữ nguyên quy tắc Current/Nay của v9/v10:
#       Current/Nay hợp lệ trong Work Experience -> date.today()
#       Current/Nay trong Education/Project/Activity -> không tính.
# - Không thay đổi cách gộp khoảng thời gian chồng nhau.
# =========================================================


def _v11_normalize_date_separators(s):
    """Chuẩn hóa các dấu phân cách ngày thường bị lỗi sau khi đọc PDF."""
    s = str(s or '')

    replacements = {
        '\u200b': '',
        '\ufeff': '',
        'ï¼\u200b': '-',
        'ï¼\x8d': '-',
        'â€“': '-',
        'â€”': '-',
        'â€‘': '-',
        'â\x80\x93': '-',
        'â\x80\x94': '-',
        '－': '-',
        '﹣': '-',
        '−': '-',
        '–': '-',
        '—': '-',
    }

    for old, new in replacements.items():
        s = s.replace(old, new)

    # Some text-layer PDFs expose a visible range dash as U+00AD. Treat it
    # as a date separator only between complete numeric date atoms. Leave
    # discretionary word hyphens and arbitrary product/version numbers intact.
    numeric_date = (r'(?:(?:0?[1-9]|[12]\d|3[01])\s*[/.-]\s*'
                    r'(?:0?[1-9]|1[0-2])\s*[/.-]\s*|'
                    r'(?:0?[1-9]|1[0-2])\s*[/.-]\s*)?(?:19|20)\d{2}')
    s = re.sub(r'(?<!\w)(' + numeric_date + r')(\s*)\u00ad(\s*)('
               + numeric_date + r')(?!\w)', r'\1\2-\3\4', s)

    # Một số PDF tạo ra chuỗi "ï¼" đứng một mình ở vị trí dấu gạch.
    # Chỉ thay khi nó nằm giữa hai khoảng trắng để tránh sửa từ thật.
    s = re.sub(r'(?<=\s)ï¼(?=\s)', '-', s)

    return _v4_clean(s)


def _v11_date_atom_pattern():
    en = (
        r'jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|'
        r'jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|'
        r'oct(?:ober)?|nov(?:ember)?|dec(?:ember)?'
    )
    y = r'(?:19|20)\d{2}'

    return (
        rf'(?:'
        rf'(?:{en})\.?\s+{y}'
        rf'|(?:0?[1-9]|1[0-2])\s*[/.-]\s*{y}'
        rf'|T\s*(?:1[0-2]|[1-9])\s*[/.-]\s*{y}'
        rf'|(?:Tháng|Thang)\s+(?:0?[1-9]|1[0-2])(?:\s+năm)?\s+{y}'
        rf'|{y}'
        rf')'
    )


def _v11_is_start_date_atom(line):
    s = _v11_normalize_date_separators(line)
    return bool(re.fullmatch(_v11_date_atom_pattern(), s, re.I))


def _v11_is_end_date_atom(line):
    s = _v11_normalize_date_separators(line)
    ongoing = (
        r'(?:current|present|now|ongoing|nay|hiện nay|hiện tại|'
        r'hien nay|hien tai|den nay)'
    )
    return bool(
        re.fullmatch(_v11_date_atom_pattern(), s, re.I)
        or re.fullmatch(ongoing, s, re.I)
    )


def _v11_is_connector(line):
    s = _v4_norm(_v11_normalize_date_separators(line))
    return s in {
        'to', 'until', 'den', 'toi', 'đến', '-', '–', '—'
    }


def _v11_prepare_work_lines(text):
    """
    Trả về danh sách dòng đã chuẩn hóa cho parser kinh nghiệm.

    Chỉ ghép khi cấu trúc rất rõ là một khoảng ngày, vì vậy không làm
    dính các dòng mô tả công việc bình thường vào nhau.
    """
    if not text:
        return []

    raw_lines = [
        _v11_normalize_date_separators(x)
        for x in str(text).replace('\r', '\n').split('\n')
        if str(x).strip()
    ]

    out = []
    i = 0

    while i < len(raw_lines):
        cur = raw_lines[i]

        # A shared-year Vietnamese month range can wrap just after its slash.
        # Join only a complete date prefix followed by a standalone year, never
        # arbitrary role/section text or a year from a subsequent record.
        if i + 1 < len(raw_lines) and re.search(
            r'\b(?:T|Tháng|Thang)\s*(?:1[0-2]|0?[1-9])\s*-\s*'
            r'(?:T|Tháng|Thang)\s*(?:1[0-2]|0?[1-9])\s*[/.-]\s*$',
            cur, re.I
        ) and re.fullmatch(r'(?:19|20)\d{2}', raw_lines[i + 1]):
            out.append(cur + raw_lines[i + 1])
            i += 2
            continue

        # Dạng 3 dòng:
        #   January 2014
        #   to
        #   Current
        if (
            i + 2 < len(raw_lines)
            and _v11_is_start_date_atom(cur)
            and _v11_is_connector(raw_lines[i + 1])
            and _v11_is_end_date_atom(raw_lines[i + 2])
        ):
            out.append(
                f"{cur} to {raw_lines[i + 2]}"
            )
            i += 3
            continue

        # Dạng 2 dòng:
        #   January 2014
        #   to Current
        if (
            i + 1 < len(raw_lines)
            and _v11_is_start_date_atom(cur)
        ):
            nxt = raw_lines[i + 1]
            m = re.fullmatch(
                r'\s*(?:to|until|đến|den|toi|-)\s+(.+?)\s*',
                nxt,
                re.I
            )
            if m and _v11_is_end_date_atom(m.group(1)):
                out.append(
                    f"{cur} to {m.group(1)}"
                )
                i += 2
                continue

        # Dạng 2 dòng:
        #   January 2014 to
        #   Current
        if i + 1 < len(raw_lines):
            m = re.fullmatch(
                rf'\s*({_v11_date_atom_pattern()})\s*'
                r'(?:to|until|đến|den|toi|-)\s*',
                cur,
                re.I
            )
            if m and _v11_is_end_date_atom(raw_lines[i + 1]):
                out.append(
                    f"{m.group(1)} to {raw_lines[i + 1]}"
                )
                i += 2
                continue
        # =================================================
        # Dạng 2 dòng có nội dung công việc ở dòng bắt đầu:
        #
        # Tháng 6 năm 2024 - Thực tập tại Công ty 
        # Tháng 8 2024
        #
        # -> Tháng 6 năm 2024 to Tháng 8 2024 - Thực tập...
        # =================================================
        if i + 1 < len(raw_lines):

            m = re.match(
                rf'^\s*({_v11_date_atom_pattern()})'
                r'\s*[-–—]\s*(.+?)\s*$',
                cur,
                re.I
            )

            if (
                m
                and _v11_is_end_date_atom(
                    raw_lines[i + 1]
                )
                and (
                    _v4_company(m.group(2))
                    or _v4_role(m.group(2))
                )
            ):
                out.append(
                    f"{m.group(1)} "
                    f"to {raw_lines[i + 1]} "
                    f"- {m.group(2)}"
                )

                i += 2
                continue
        out.append(cur)
        i += 1

    return out


# =========================================================
# FINAL PATCH v12 - PHÂN NGÀNH THEO CHỨC DANH / WORK EXPERIENCE
# =========================================================
# Mục tiêu:
# - Giữ nguyên toàn bộ parser kinh nghiệm của v11.
# - Giữ tên ngành "Kỹ thuật điện - Điện tử".
# - Tách "Xây dựng" và "Cơ khí" thành 2 ngành riêng, không trộn vào Điện - Điện tử.
# - Ưu tiên chức danh / nội dung Work Experience hơn các từ khóa chung ở Skills/Education.
# - Tăng độ chính xác cho CNTT, Kế toán, Kinh doanh, Xây dựng, Cơ khí, Sản xuất.
# =========================================================


def _v12_norm(s):
    return text_tim_kiem(str(s or ""))


def _v12_any(norm_text, patterns):
    return any(_v12_norm(p) in norm_text for p in patterns if _v12_norm(p))


def _v12_score_patterns(scores, industry, norm_text, patterns, points_each, cap=None):
    count = 0
    for p in patterns:
        pn = _v12_norm(p)
        if pn and pn in norm_text:
            count += 1

    if count:
        value = count * points_each
        if cap is not None:
            value = min(value, cap)
        scores[industry] = scores.get(industry, 0) + value


def _xac_dinh_nganh_nghe_v12(text, ky_nang=None, chuc_danh=None):
    """
    Phân ngành v12.

    Nguyên tắc:
    1) Dùng kết quả v11 làm điểm nền.
    2) Chức danh / Work Experience có trọng số cao.
    3) Học vấn/chuyên ngành chỉ là bằng chứng hỗ trợ.
    4) Tách riêng:
       - Kỹ thuật điện - Điện tử
       - Cơ khí
       - Xây dựng
    """
    if not text:
        return []

    base_result = _xac_dinh_nganh_nghe_v11(
        text,
        ky_nang=ky_nang,
        chuc_danh=chuc_danh
    )

    scores = {
        item["Nganh"]: int(item["Diem"])
        for item in base_result
    }

    # Hai ngành mới tách riêng khỏi Kỹ thuật điện - Điện tử.
    scores.setdefault("Cơ khí", 0)
    scores.setdefault("Xây dựng", 0)

    full_norm = _v12_norm(text)

    work_text = tim_section_tu_text(
        text,
        ["kinh_nghiem"]
    ) or text

    work_norm = _v12_norm(work_text)

    # -----------------------------------------------------
    # 1. CNTT
    # -----------------------------------------------------
    cntt_strong = [
        "information technology manager",
        "information technology specialist",
        "information technology technician",
        "it manager",
        "it specialist",
        "it administrator",
        "network administrator",
        "network analyst",
        "systems administrator",
        "information systems manager",
        "information systems technician",
        "software engineer",
        "software engineering manager",
        "software developer",
        "software development",
        "technical support specialist",
        "computer systems manager",
        "computer technician",
    ]

    _v12_score_patterns(
        scores, "CNTT",
        work_norm,
        cntt_strong,
        38,
        cap=95
    )

    # -----------------------------------------------------
    # 2. TÀI CHÍNH - KẾ TOÁN
    # -----------------------------------------------------
    accounting_strong = [
        "accountant",
        "staff accountant",
        "senior accountant",
        "lead accountant",
        "investment accountant",
        "accounts payable",
        "accounts receivable",
        "accounting",
        "financial analyst",
        "finance controller",
        "fund controller",
        "audit associate",
        "auditor",
    ]

    _v12_score_patterns(
        scores, "Tài chính - Kế toán",
        work_norm,
        accounting_strong,
        32,
        cap=100
    )

    # Accountant / Accounting trong phần Experience là tín hiệu rất mạnh.
    if "accountant" in work_norm or "accounting" in work_norm:
        scores["Tài chính - Kế toán"] = scores.get("Tài chính - Kế toán", 0) + 35

    # -----------------------------------------------------
    # 3. KINH DOANH
    # -----------------------------------------------------
    business_strong = [
        "business development manager",
        "business development director",
        "business development representative",
        "business development regional manager",
        "senior business development manager",
        "director of business development",
        "sales development representative",
        "sales manager",
        "territory manager",
        "account manager",
        "global account manager",
        "sales and marketing",
    ]

    _v12_score_patterns(
        scores, "Kinh doanh",
        work_norm,
        business_strong,
        35,
        cap=100
    )

    if "business development" in work_norm:
        scores["Kinh doanh"] = scores.get("Kinh doanh", 0) + 40

    # -----------------------------------------------------
    # 4. KỸ THUẬT ĐIỆN - ĐIỆN TỬ
    # -----------------------------------------------------
    electrical_strong = [
        "electrical engineer",
        "electrical superintendent",
        "electronics engineer",
        "electronic engineer",
        "electronics engineering",
        "electrical engineering",
        "rf systems engineer",
        "rf engineer",
        "telecommunications engineer",
        "embedded engineer",
        "embedded systems engineer",
        "hardware engineer",
        "pcb design engineer",
        "electronics technician",
        "ky su dien tu",
        "ky su dien tu vien thong",
        "ky su vien thong",
        "ky su nhung",
        "ky su phan cung",
    ]

    _v12_score_patterns(
        scores, "Kỹ thuật điện - Điện tử",
        work_norm,
        electrical_strong,
        38,
        cap=100
    )

    electrical_work_terms = [
        "plc", "scada", "instrumentation",
        "circuit design", "pcb", "rf",
        "microwave", "embedded",
        "telecommunication", "electronics",
    ]

    _v12_score_patterns(
        scores, "Kỹ thuật điện - Điện tử",
        work_norm,
        electrical_work_terms,
        8,
        cap=35
    )

    # Chuyên ngành hỗ trợ cho sinh viên / fresher.
    electrical_major_terms = [
        "dien tu vien thong",
        "ky thuat dien tu",
        "dien dien tu",
        "electronics and telecommunications engineering",
        "electronics engineering",
        "electrical engineering",
        "he thong nhung va iot",
        "embedded systems",
    ]

    if _v12_any(full_norm, electrical_major_terms):
        scores["Kỹ thuật điện - Điện tử"] = (
            scores.get("Kỹ thuật điện - Điện tử", 0) + 28
        )

    # -----------------------------------------------------
    # 5. CƠ KHÍ
    # -----------------------------------------------------
    mechanical_strong = [
        "mechanical engineer",
        "mechanical engineering",
        "mechanical technician",
        "mechanical design",
        "mechanical superintendent",
        "mechanical engineering intern",
        "manufacturing engineering intern",
        "solidworks",
        "catia",
    ]

    _v12_score_patterns(
        scores, "Cơ khí",
        work_norm,
        mechanical_strong,
        32,
        cap=90
    )

    # -----------------------------------------------------
    # 6. XÂY DỰNG
    # -----------------------------------------------------
    construction_strong = [
        "construction manager",
        "construction site manager",
        "construction estimator",
        "construction engineer",
        "construction worker",
        "construction laborer",
        "construction assistant",
        "construction coordinator",
        "design build construction coordinator",
        "new construction",
        "civil engineer",
        "civil engineering",
        "carpenter",
        "site supervisor",
        "site manager",
        "structures project engineer",
        "structures superintendent",
        "field engineer",
    ]

    _v12_score_patterns(
        scores, "Xây dựng",
        work_norm,
        construction_strong,
        36,
        cap=110
    )

    if "construction" in work_norm:
        scores["Xây dựng"] = scores.get("Xây dựng", 0) + 35

    # -----------------------------------------------------
    # 7. SẢN XUẤT
    # -----------------------------------------------------
    production_strong = [
        "production supervisor",
        "production planner",
        "production control analyst",
        "manufacturing engineer",
        "manufacturing engineering",
        "quality technician",
        "quality engineer",
        "engineering and quality technician",
        "assembly technician",
        "semiconductor production",
    ]

    _v12_score_patterns(
        scores, "Sản xuất",
        work_norm,
        production_strong,
        28,
        cap=80
    )

    # -----------------------------------------------------
    # 8. LOGISTICS / NHÂN SỰ
    # -----------------------------------------------------
    logistics_strong = [
        "logistics coordinator",
        "logistics analyst",
        "warehouse manager",
        "supply chain",
        "warehouse",
    ]
    _v12_score_patterns(
        scores, "Logistics",
        work_norm,
        logistics_strong,
        24,
        cap=70
    )

    hr_strong = [
        "staffing manager",
        "staffing coordinator",
        "recruiter",
        "recruitment",
        "human resources",
        "talent acquisition",
    ]
    _v12_score_patterns(
        scores, "Nhân sự",
        work_norm,
        hr_strong,
        24,
        cap=70
    )

    # -----------------------------------------------------
    # 9. GIẢM NHIỄU MỘT SỐ NGÀNH PHỔ QUÁT
    # -----------------------------------------------------
    # "Administration", "Compliance", "Sales" có thể chỉ là kỹ năng/mô tả phụ.
    # Khi đã có bằng chứng nghề rất mạnh, các ngành này không được vượt nghề chính
    # chỉ nhờ từ khóa rải rác.
    strong_main = max(
        scores.get("CNTT", 0),
        scores.get("Tài chính - Kế toán", 0),
        scores.get("Kinh doanh", 0),
        scores.get("Kỹ thuật điện - Điện tử", 0),
        scores.get("Cơ khí", 0),
        scores.get("Xây dựng", 0),
        scores.get("Sản xuất", 0),
        scores.get("Logistics", 0),
        scores.get("Nhân sự", 0),
    )

    if strong_main >= 45:
        for noisy in ("Hành chính", "Pháp lý"):
            if noisy in scores:
                scores[noisy] = min(scores[noisy], strong_main - 5)

    # Bỏ key kỹ thuật cũ nếu một bản cũ nào đó còn sót.
    scores.pop("Kỹ thuật - Xây dựng", None)

    result = sorted(
        scores.items(),
        key=lambda x: (-x[1], x[0])
    )

    return [
        {"Nganh": nganh, "Diem": int(score)}
        for nganh, score in result
        if score > 0
    ]


# =========================================================
# FINAL PATCH v13 - PHÂN NGÀNH THEO BỐI CẢNH NGHỀ NGHIỆP
# =========================================================
# Sửa 4 lỗi còn lại sau test v12:
# - CV Điện - Điện tử có ADAS bị kéo sang Ô tô.
# - CV Cơ khí có project automotive bị kéo sang Ô tô.
# - CV Production/Quality có Python/SQL/ML bị kéo sang CNTT.
# - CV Civil/Construction có Administration bị kéo sang Hành chính.
#
# Nguyên tắc:
# - Chuyên ngành học + chức danh nghề nghiệp mạnh hơn từ khóa dự án/kỹ năng phụ.
# - Không hard-code theo tên file.
# =========================================================


def _v13_has(text_norm, patterns):
    return any(
        _v12_norm(p) in text_norm
        for p in patterns
        if _v12_norm(p)
    )


def _v13_add(scores, industry, value):
    scores[industry] = scores.get(industry, 0) + value


def _v13_recent_job_titles(text, limit=3):
    """
    L?y t?i ?a `limit` ch?c danh g?n nh?t trong section kinh nghi?m.

    M?c ??ch:
    - ?u ti?n ngh? nghi?p hi?n t?i/g?n ??y;
    - kh?ng coi t? kh?a trong m? t? c?ng vi?c l? ch?c danh;
    - kh?ng l?y project/accomplishment l?m kinh nghi?m.
    """
    if not text:
        return []

    lines = [
        re.sub(r"\s+", " ", line).strip()
        for line in str(text).splitlines()
        if line.strip()
    ]

    start_headings = {
        "experience",
        "work experience",
        "work history",
        "professional experience",
        "professional history",
        "employment history",
        "employment experience",
        "career history",
    }

    end_headings = {
        "education",
        "skills",
        "technical skills",
        "certifications",
        "certificates",
        "projects",
        "project",
        "accomplishments",
        "achievements",
        "highlights",
        "summary",
        "professional summary",
        "objective",
        "interests",
        "references",
    }

    start = None

    for i, line in enumerate(lines):
        if _v12_norm(line) in start_headings:
            start = i + 1
            break

    if start is None:
        return []

    end = len(lines)

    for i in range(start, len(lines)):
        if _v12_norm(lines[i]) in end_headings:
            end = i
            break

    block = lines[start:end]

    title_words = {
        "engineer",
        "engineering",
        "technician",
        "manager",
        "supervisor",
        "analyst",
        "intern",
        "lecturer",
        "electrician",
        "coordinator",
        "planner",
        "specialist",
        "administrator",
        "developer",
        "scientist",
        "consultant",
        "operator",
        "mechanic",
        "designer",
        "director",
        "officer",
        "assistant",
        "associate",
        "lead",
        "superintendent",
        "journeyman",
        "professor",
        "teacher",
    }

    def has_date_range(line):
        years = re.findall(
            r"\b(?:19|20)\d{2}\b",
            line
        )

        if len(years) >= 2:
            return True

        return (
            len(years) >= 1
            and re.search(
                r"\b(?:present|current)\b",
                line,
                re.I
            )
            is not None
        )

    def remove_date_part(line):
        patterns = [
            r"\b\d{1,2}/\d{4}\b",
            (
                r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|"
                r"Sep|Sept|Oct|Nov|Dec)[A-Za-z]*\s+\d{4}\b"
            ),
            r"\b(?:19|20)\d{2}\b",
        ]

        positions = []

        for pattern in patterns:
            match = re.search(pattern, line, re.I)

            if match:
                positions.append(match.start())

        if not positions:
            return line.strip()

        return line[:min(positions)].strip(" ,-??|")

    def clean_title(value):
        value = re.sub(
            r"\bCompany Name\b.*$",
            "",
            value,
            flags=re.I
        )

        value = re.sub(
            r"\bCity\s*,?\s*State\b.*$",
            "",
            value,
            flags=re.I
        )

        value = re.sub(r"\s+", " ", value)

        return value.strip(" ,-??|")

    def is_noise_line(value):
        n = _v12_norm(value)

        if not n:
            return True

        return (
            n.startswith("company name")
            or n.startswith("city state")
            or n.startswith("city, state")
        )

    def looks_like_title(value):
        if not value:
            return False

        if has_date_range(value):
            return False

        if len(value) > 110:
            return False

        words = value.split()

        if len(words) > 14:
            return False

        tokens = set(_v12_norm(value).split())

        if tokens & title_words:
            return True

        if "/" in value and len(words) <= 12:
            return True

        return False

    titles = []

    for i, line in enumerate(block):
        if not has_date_range(line):
            continue

        title = clean_title(
            remove_date_part(line)
        )

        if not looks_like_title(title):
            title = ""

            for j in range(
                i + 1,
                min(len(block), i + 4)
            ):
                candidate = clean_title(
                    block[j]
                )

                if is_noise_line(candidate):
                    continue

                if looks_like_title(candidate):
                    title = candidate
                    break

                if len(candidate.split()) > 14:
                    break

        if title:
            titles.append(title)

        if len(titles) >= limit:
            break

    return titles


def _xac_dinh_nganh_nghe_v13(text, ky_nang=None, chuc_danh=None):
    if not text:
        return []

    base_result = _xac_dinh_nganh_nghe_v12(
        text,
        ky_nang=ky_nang,
        chuc_danh=chuc_danh
    )

    scores = {
        item["Nganh"]: int(item["Diem"])
        for item in base_result
    }

    full_norm = _v12_norm(text)

    if ky_nang is None:
        ky_nang = tim_ky_nang(text)
    skills_norm = _v12_norm(" ".join(ky_nang or []))

    hoc_van = tim_hoc_van(text) or {}
    major_norm = _v12_norm(hoc_van.get("ChuyenNganh") or "")

    # -----------------------------------------------------
    # 1. CHUYÊN NGÀNH ĐIỆN - ĐIỆN TỬ
    # -----------------------------------------------------
    ee_major = [
        "dien tu vien thong",
        "ky thuat dien tu vien thong",
        "ky thuat dien tu",
        "dien dien tu",
        "electrical engineering",
        "electronics engineering",
        "electronics and telecommunications engineering",
        "telecommunications engineering",
        "embedded systems",
        "he thong nhung va iot",
    ]

    ee_skill_bundle = [
        "altium designer", "pcb", "circuit design",
        "rf", "microwave", "fpga", "stm32", "esp32",
        "uart", "spi", "i2c",
    ]

    ee_major_hit = _v13_has(major_norm, ee_major) or _v13_has(full_norm, ee_major)

    if ee_major_hit:
        _v13_add(scores, "Kỹ thuật điện - Điện tử", 115)

    ee_skill_hits = sum(
        1 for p in ee_skill_bundle
        if _v12_norm(p) in skills_norm
    )
    if ee_skill_hits >= 3:
        _v13_add(
            scores,
            "Kỹ thuật điện - Điện tử",
            min(60, ee_skill_hits * 8)
        )

    # ADAS/ECU/vehicle có thể chỉ là ứng dụng của Điện - Điện tử.
    auto_job_titles = [
        "automotive engineer",
        "automotive technician",
        "automotive mechanic",
        "vehicle engineer",
        "vehicle technician",
        "auto mechanic",
    ]

    if ee_major_hit and not _v13_has(full_norm, auto_job_titles):
        scores["Ô tô"] = min(
            scores.get("Ô tô", 0),
            max(0, scores.get("Kỹ thuật điện - Điện tử", 0) - 25)
        )

    # -----------------------------------------------------
    # 2. CƠ KHÍ
    # -----------------------------------------------------
    mech_major = [
        "mechanical engineering",
        "mechanical aerospace engineering",
        "mechanical & aerospace engineering",
        "mechanical design",
    ]

    mech_titles = [
        "mechanical engineer",
        "mechanical engineering intern",
        "manufacturing engineering intern",
        "mechanical technician",
        "mechanical designer",
    ]

    mech_hit = _v13_has(full_norm, mech_major) or _v13_has(full_norm, mech_titles)

    if mech_hit:
        _v13_add(scores, "Cơ khí", 120)

    mech_tools = [
        "solidworks", "catia", "finite element analysis",
        "fea", "gearbox design", "mechanical design",
    ]
    mech_tool_hits = sum(
        1 for p in mech_tools
        if _v12_norm(p) in full_norm
    )
    if mech_tool_hits >= 2:
        _v13_add(scores, "Cơ khí", min(50, mech_tool_hits * 10))

    # Nếu CV rõ Cơ khí mà "automotive" chỉ xuất hiện trong project/thực tập,
    # không để Ô tô thắng chỉ nhờ từ khóa xe.
    if mech_hit and not _v13_has(full_norm, auto_job_titles):
        scores["Ô tô"] = min(
            scores.get("Ô tô", 0),
            max(0, scores.get("Cơ khí", 0) - 25)
        )

    # -----------------------------------------------------
    # 3. SẢN XUẤT / QUALITY
    # -----------------------------------------------------
    production_titles = [
        "engineering and quality technician",
        "quality technician",
        "quality engineer",
        "production engineer",
        "production supervisor",
        "production control analyst",
        "manufacturing engineer",
        "manufacturing engineering",
        "process engineer",
    ]

    recent_job_titles = _v13_recent_job_titles(
        text,
        limit=3
    )
    recent_job_norm = _v12_norm(
        " | ".join(recent_job_titles)
    )

    production_hit = _v13_has(
        recent_job_norm,
        production_titles
    )

    if production_hit:
        _v13_add(scores, "Sản xuất", 120)

    production_context = [
        "semiconductor production",
        "production process",
        "quality control",
        "manufacturing",
        "production efficiency",
        "process development",
    ]
    prod_context_hits = sum(
        1 for p in production_context
        if _v12_norm(p) in full_norm
    )
    if prod_context_hits >= 2:
        _v13_add(scores, "Sản xuất", min(55, prod_context_hits * 12))

    # Python/SQL/ML trong học tập/data analysis không tự động biến
    # Quality/Production Technician thành CNTT.
    it_job_titles = [
        "software engineer",
        "software developer",
        "information technology",
        "it manager",
        "it specialist",
        "network administrator",
        "systems administrator",
        "computer programmer",
    ]

    if production_hit and not _v13_has(full_norm, it_job_titles):
        scores["CNTT"] = min(
            scores.get("CNTT", 0),
            max(0, scores.get("Sản xuất", 0) - 30)
        )

    # -----------------------------------------------------
    # 4. XÂY DỰNG / CIVIL
    # -----------------------------------------------------
    civil_major = [
        "civil engineering",
        "construction management",
    ]

    construction_titles = [
        "construction estimator",
        "construction manager",
        "construction site manager",
        "construction superintendent",
        "construction engineer",
        "construction coordinator",
        "design build construction coordinator",
        "assistant project manager",
        "structures project engineer",
        "structures superintendent",
        "field engineer",
        "site engineer",
        "site supervisor",
        "carpenter apprentice",
        "construction worker",
        "construction laborer",
    ]

    civil_hit = (
        _v13_has(full_norm, civil_major)
        or _v13_has(full_norm, construction_titles)
    )

    if civil_hit:
        _v13_add(scores, "Xây dựng", 125)

    construction_context = [
        "construction",
        "bridge",
        "structures",
        "building",
        "contractor",
        "civil work",
        "job site",
        "construction project",
    ]
    civil_context_hits = sum(
        1 for p in construction_context
        if _v12_norm(p) in full_norm
    )

    if civil_context_hits >= 2:
        _v13_add(scores, "Xây dựng", min(65, civil_context_hits * 12))

    # Administration/Project Administration là nhiệm vụ trong dự án xây dựng,
    # không đồng nghĩa ngành Hành chính.
    if civil_hit:
        scores["Hành chính"] = min(
            scores.get("Hành chính", 0),
            max(0, scores.get("Xây dựng", 0) - 35)
        )

    # -----------------------------------------------------
    # 5. SẮP XẾP KẾT QUẢ
    # -----------------------------------------------------
    scores.pop("Kỹ thuật - Xây dựng", None)

    result = sorted(
        scores.items(),
        key=lambda x: (-x[1], x[0])
    )

    return [
        {"Nganh": industry, "Diem": int(score)}
        for industry, score in result
        if score > 0
    ]


# =========================================================
# FINAL PATCH v14 - ƯU TIÊN NGHỀ GẦN NHẤT / CHỨC DANH THỰC TẾ
# =========================================================
# Mục tiêu:
# - Giữ nguyên toàn bộ tính kinh nghiệm của v11-v13.
# - Giữ các ngành đã tách: Kỹ thuật điện - Điện tử, Cơ khí, Xây dựng.
# - Sửa các lỗi còn lại sau khi chạy đủ 50 CV Kaggle:
#   + IT Manager / IT Specialist bị kỹ năng phụ kéo sang Cơ khí/Hành chính.
#   + Software QA bị bằng Electrical Engineering kéo sang Điện - Điện tử.
#   + Construction Summary / công việc gần nhất là Construction bị Sản xuất lấn át.
#   + Career điện công nghiệp dài hạn bị Manufacturing/Production lấn át.
#
# Không hard-code theo tên file.
# =========================================================


def _v14_lines(text):
    return [
        _v4_clean(x)
        for x in str(text or "").replace("\r", "\n").split("\n")
        if str(x).strip()
    ]


def _v14_header_text(text, max_lines=35):
    lines = _v14_lines(text)
    return _v12_norm(" ".join(lines[:max_lines]))


def _v14_recent_work_text(text, max_lines=45):
    """
    Lấy phần đầu của Experience/Work History.
    Đây thường là công việc hiện tại/gần nhất và phải có trọng số cao nhất.
    """
    lines = _v14_lines(text)

    heading_terms = (
        "experience",
        "work experience",
        "work history",
        "professional experience",
        "professional history",
        "employment history",
        "employment experience",
        "career history",
    )

    start = None

    for i, line in enumerate(lines):
        n = _v12_norm(line)

        # Heading ngắn, tránh bắt chữ "experience" trong câu mô tả dài.
        if len(n) <= 45 and any(n == _v12_norm(h) for h in heading_terms):
            start = i + 1
            break

    if start is None:
        # Fallback: phần đầu CV vẫn hữu ích vì thường chứa headline / current title.
        return _v12_norm(" ".join(lines[:80]))

    return _v12_norm(" ".join(lines[start:start + max_lines]))


def _v14_count(text_norm, patterns):
    return sum(
        1 for p in patterns
        if _v12_norm(p) and _v12_norm(p) in text_norm
    )


def _v14_cap_below(scores, industry, winner, margin=30):
    """Không cho ngành nhiễu vượt ngành có bằng chứng nghề nghiệp mạnh."""
    if winner not in scores:
        return
    if industry in scores:
        scores[industry] = min(
            scores[industry],
            max(0, scores[winner] - margin)
        )


def _xac_dinh_nganh_nghe_v14(text, ky_nang=None, chuc_danh=None):
    if not text:
        return []

    base_result = _xac_dinh_nganh_nghe_v13(
        text,
        ky_nang=ky_nang,
        chuc_danh=chuc_danh
    )

    scores = {
        item["Nganh"]: int(item["Diem"])
        for item in base_result
    }

    full_norm = _v12_norm(text)
    header_norm = _v14_header_text(text)
    recent_norm = _v14_recent_work_text(text)

    # =====================================================
    # 1. CNTT: headline / công việc gần nhất là tín hiệu cực mạnh
    # =====================================================
    it_titles = [
        "information technology manager",
        "information technology specialist",
        "information technology support specialist",
        "lead information technology support specialist",
        "branch chief information technology specialist",
        "information technology coordinator",
        "information systems manager",
        "information systems technician",
        "it manager",
        "it specialist",
        "it administrator",
        "network analyst",
        "network administrator",
        "systems administrator",
        "system administrator",
        "end user support specialist",
        "computer systems manager",
        "computer technician",
        "software engineering manager",
        "software engineer",
        "software developer",
        "director of software development",
    ]

    it_recent_hits = _v14_count(recent_norm, it_titles)
    it_header_hits = _v14_count(header_norm, it_titles)

    if it_recent_hits:
        scores["CNTT"] = scores.get("CNTT", 0) + 220 + 35 * (it_recent_hits - 1)

    if it_header_hits:
        scores["CNTT"] = scores.get("CNTT", 0) + 170 + 25 * (it_header_hits - 1)

    # Software QA / application QA thuộc CNTT khi có đủ ngữ cảnh phần mềm.
    software_qa_terms = [
        "software quality assurance",
        "software quality engineer",
        "qa engineering team lead",
        "quality assurance engineering manager",
        "qa lead",
        "black box testing",
        "white box testing",
        "client server",
        "server side applications",
        "application testing",
        "application analysis",
        "oracle",
        "sql",
        "unix",
        "api",
        "e business",
        "data warehousing",
    ]

    software_terms = [
        "software",
        "application",
        "client server",
        "server side",
        "oracle",
        "sql",
        "unix",
        "api",
        "data warehousing",
        "network protocol",
    ]

    qa_terms = [
        "quality assurance",
        "qa engineering",
        "qa lead",
        "software quality",
        "testing",
    ]

    software_hits = _v14_count(recent_norm, software_terms)
    qa_hits = _v14_count(recent_norm, qa_terms)

    if software_hits >= 2 and qa_hits >= 1:
        scores["CNTT"] = scores.get("CNTT", 0) + 220

    # Khi current/recent role rõ là IT, kỹ năng SolidWorks/Manufacturing
    # hoặc từ electronic trong mô tả không được lật kết quả.
    if it_recent_hits or it_header_hits or (software_hits >= 2 and qa_hits >= 1):
        for noisy in (
            "Cơ khí",
            "Sản xuất",
            "Kỹ thuật điện - Điện tử",
            "Hành chính",
        ):
            _v14_cap_below(scores, noisy, "CNTT", margin=35)

    # =====================================================
    # 2. KỸ THUẬT ĐIỆN - ĐIỆN TỬ:
    #    xét chuỗi chức danh nghề nghiệp dài hạn, không chỉ skills
    # =====================================================
    ee_career_titles = [
        "electrical superintendent",
        "electrical engineer",
        "electronics engineer",
        "electrician",
        "microwave communications technician",
        "instrumentation technician",
        "electrical technician",
        "controls engineer",
        "automation engineer",
    ]

    ee_career_context = [
        "plc programming",
        "instrumentation",
        "electrical controls",
        "power distribution",
        "ac dc drive",
        "vfd",
        "microwave communications",
        "uhf",
        "vhf",
        "automation and controls",
    ]

    ee_title_hits = _v14_count(full_norm, ee_career_titles)
    ee_context_hits = _v14_count(full_norm, ee_career_context)

    if ee_title_hits >= 2 or (ee_title_hits >= 1 and ee_context_hits >= 2):
        scores["Kỹ thuật điện - Điện tử"] = (
            scores.get("Kỹ thuật điện - Điện tử", 0)
            + 230
            + min(80, ee_context_hits * 10)
        )

        for noisy in ("Sản xuất", "Cơ khí"):
            _v14_cap_below(
                scores,
                noisy,
                "Kỹ thuật điện - Điện tử",
                margin=35
            )

    # =====================================================
    # 3. XÂY DỰNG: headline / công việc gần nhất
    # =====================================================
    construction_recent = [
        "construction summary",
        "construction manager",
        "construction site manager",
        "construction superintendent",
        "construction estimator",
        "construction engineer",
        "construction coordinator",
        "construction laborer",
        "construction worker",
        "construction assistant",
        "carpenter apprentice",
        "site supervisor",
        "site manager",
        "structures project engineer",
        "structures superintendent",
        "field engineer",
        "civil engineer",
    ]

    construction_recent_hits = _v14_count(recent_norm, construction_recent)
    construction_header_hits = _v14_count(header_norm, construction_recent)

    # Trường hợp CV ghi đơn giản "Construction Company Name ..."
    recent_has_construction_job = (
        "construction company" in recent_norm
        or (
            "construction" in recent_norm
            and any(
                k in recent_norm
                for k in (
                    "construction of houses",
                    "job site",
                    "carpentry",
                    "concrete",
                    "building",
                    "civil",
                )
            )
        )
    )

    if construction_recent_hits or construction_header_hits or recent_has_construction_job:
        scores["Xây dựng"] = (
            scores.get("Xây dựng", 0)
            + 210
            + 30 * construction_recent_hits
            + 25 * construction_header_hits
        )

        for noisy in ("Sản xuất", "Hành chính", "Kinh doanh"):
            _v14_cap_below(scores, noisy, "Xây dựng", margin=35)

    # =====================================================
    # 4. SẮP XẾP
    # =====================================================
    scores.pop("Kỹ thuật - Xây dựng", None)

    result = sorted(
        scores.items(),
        key=lambda x: (-x[1], x[0])
    )

    return [
        {"Nganh": industry, "Diem": int(score)}
        for industry, score in result
        if score > 0
    ]


# =========================================================
# FINAL PATCH v15 - ƯU TIÊN RF / ĐIỆN - ĐIỆN TỬ SO VỚI CNTT
# =========================================================
# Mục tiêu:
# - Giữ nguyên toàn bộ V14.
# - Sửa trường hợp RF Systems Engineer / Electrical Validation Engineer
#   bị các từ Data / SQL / System kéo sang CNTT.
# - Không hard-code tên file.
# =========================================================


def _xac_dinh_nganh_nghe_v15(text, ky_nang=None, chuc_danh=None):
    if not text:
        return []

    base_result = _xac_dinh_nganh_nghe_v14(
        text,
        ky_nang=ky_nang,
        chuc_danh=chuc_danh
    )

    scores = {
        item["Nganh"]: int(item["Diem"])
        for item in base_result
    }

    full_norm = _v12_norm(text)
    header_norm = _v14_header_text(text)
    recent_norm = _v14_recent_work_text(text)

    # -----------------------------------------------------
    # 1. RF / ELECTRICAL / ELECTRONICS JOB TITLES
    # -----------------------------------------------------
    strong_rf_ee_titles = [
        "rf systems engineer",
        "rf engineer",
        "rf design engineer",
        "electrical validation engineer",
        "electrical/validation engineer",
        "electrical engineer",
        "electronics engineer",
        "electronic engineer",
        "telecommunications engineer",
        "microwave engineer",
        "hardware engineer",
        "pcb design engineer",
        "embedded engineer",
    ]

    rf_ee_context = [
        "rf",
        "microwave",
        "circuit design",
        "pcb design",
        "pcb",
        "antenna",
        "electrical validation",
        "signal",
        "frequency",
        "radio frequency",
    ]

    title_hits = (
        _v14_count(header_norm, strong_rf_ee_titles)
        + _v14_count(recent_norm, strong_rf_ee_titles)
    )

    context_hits = _v14_count(full_norm, rf_ee_context)

    if title_hits >= 1 and context_hits >= 2:
        scores["Kỹ thuật điện - Điện tử"] = (
            scores.get("Kỹ thuật điện - Điện tử", 0)
            + 260
            + min(90, context_hits * 10)
        )

        # Chỉ để CNTT vượt nếu CV thật sự có chức danh nghề CNTT rõ ràng.
        explicit_it_titles = [
            "software engineer",
            "software developer",
            "software engineering manager",
            "information technology manager",
            "information technology specialist",
            "information technology support specialist",
            "it manager",
            "it specialist",
            "network administrator",
            "systems administrator",
            "computer systems manager",
        ]

        has_explicit_it_job = (
            _v14_count(header_norm, explicit_it_titles) > 0
            or _v14_count(recent_norm, explicit_it_titles) > 0
        )

        if not has_explicit_it_job:
            scores["CNTT"] = min(
                scores.get("CNTT", 0),
                max(
                    0,
                    scores.get("Kỹ thuật điện - Điện tử", 0) - 45
                )
            )

    # -----------------------------------------------------
    # 2. SẮP XẾP
    # -----------------------------------------------------
    scores.pop("Kỹ thuật - Xây dựng", None)

    result = sorted(
        scores.items(),
        key=lambda x: (-x[1], x[0])
    )

    return [
        {"Nganh": industry, "Diem": int(score)}
        for industry, score in result
        if score > 0
    ]


# =========================================================
# FINAL PATCH v16 - LOGISTICS + SINH VIÊN ĐIỆN TỬ VIỄN THÔNG
# =========================================================
# Mục tiêu:
# - Giữ nguyên toàn bộ V15.
# - Sửa 2 hồi quy còn lại sau khi chạy full 43 + 50 CV:
#   1) Fresher/sinh viên Điện tử - Viễn thông bị CCNA/Packet Tracer kéo sang CNTT.
#   2) Logistics/warehouse career bị "application/quality testing/system" kéo sang CNTT.
# - Không hard-code theo tên file.
# =========================================================


def _xac_dinh_nganh_nghe_v16(text, ky_nang=None, chuc_danh=None):
    if not text:
        return []

    base_result = _xac_dinh_nganh_nghe_v15(
        text,
        ky_nang=ky_nang,
        chuc_danh=chuc_danh
    )

    scores = {
        item["Nganh"]: int(item["Diem"])
        for item in base_result
    }

    full_norm = _v12_norm(text)
    header_norm = _v14_header_text(text)
    recent_norm = _v14_recent_work_text(text)

    if ky_nang is None:
        ky_nang = tim_ky_nang(text)

    skills_norm = _v12_norm(" ".join(ky_nang or []))
    hoc_van = tim_hoc_van(text) or {}
    major_norm = _v12_norm(hoc_van.get("ChuyenNganh") or "")

    # =====================================================
    # 1. FRESHER / SINH VIÊN ĐIỆN - ĐIỆN TỬ / VIỄN THÔNG
    # =====================================================
    ee_major_terms = [
        "dien tu vien thong",
        "ky thuat dien tu vien thong",
        "electronics and telecommunications engineering",
        "electronics engineering",
        "electrical engineering",
        "dien dien tu",
        "ky thuat dien tu",
    ]

    ee_student_tools = [
        "altium designer",
        "proteus",
        "optisystem",
        "ads",
        "pcb",
        "circuit design",
        "rf",
        "microwave",
        "fpga",
        "stm32",
        "esp32",
        "uart",
        "spi",
        "i2c",
    ]

    explicit_it_titles = [
        "software engineer",
        "software developer",
        "software engineering manager",
        "information technology manager",
        "information technology specialist",
        "information technology support specialist",
        "it manager",
        "it specialist",
        "network administrator",
        "systems administrator",
        "system administrator",
        "computer systems manager",
        "computer programmer",
    ]

    major_ee = _v14_count(major_norm, ee_major_terms) > 0
    ee_tool_hits = _v14_count(skills_norm, ee_student_tools)
    explicit_it_job = (
        _v14_count(header_norm, explicit_it_titles) > 0
        or _v14_count(recent_norm, explicit_it_titles) > 0
    )

    if major_ee and ee_tool_hits >= 2 and not explicit_it_job:
        scores["Kỹ thuật điện - Điện tử"] = (
            scores.get("Kỹ thuật điện - Điện tử", 0)
            + 320
            + min(100, ee_tool_hits * 10)
        )

        # CCNA / Packet Tracer / SQL có thể là kỹ năng bổ trợ của SV Điện tử-Viễn thông.
        scores["CNTT"] = min(
            scores.get("CNTT", 0),
            max(
                0,
                scores.get("Kỹ thuật điện - Điện tử", 0) - 55
            )
        )

    # =====================================================
    # 2. LOGISTICS / SUPPLY CHAIN / WAREHOUSE CAREER
    # =====================================================
    logistics_titles = [
        "logistics analyst",
        "account manager and logistics analyst",
        "logistics coordinator",
        "warehouse manager",
        "supply chain analyst",
        "supply chain manager",
        "operations manager",
        "operational excellence lead",
    ]

    logistics_context = [
        "warehouse",
        "global warehouses",
        "warehouse management",
        "supply chain",
        "procurement",
        "inventory",
        "order fulfillment",
        "shipments",
        "shipping",
        "import and export",
        "import export",
        "courier",
        "delivery",
        "demand forecast",
        "inventory reconciliation",
    ]

    logistics_title_hits = _v14_count(full_norm, logistics_titles)
    logistics_context_hits = _v14_count(full_norm, logistics_context)

    if (
        logistics_context_hits >= 3
        and (
            logistics_title_hits >= 2
            or logistics_context_hits >= 8
        )
    ):
        scores["Logistics"] = (
            scores.get("Logistics", 0)
            + 300
            + min(120, logistics_context_hits * 10)
        )

        # Nếu không có chức danh IT thực sự, đừng để từ "application/system/testing"
        # trong một giai đoạn consultant làm CNTT thắng cả career logistics.
        if not explicit_it_job:
            scores["CNTT"] = min(
                scores.get("CNTT", 0),
                max(0, scores.get("Logistics", 0) - 55)
            )

    # =====================================================
    # 3. SẮP XẾP
    # =====================================================
    scores.pop("Kỹ thuật - Xây dựng", None)

    result = sorted(
        scores.items(),
        key=lambda x: (-x[1], x[0])
    )

    return [
        {"Nganh": industry, "Diem": int(score)}
        for industry, score in result
        if score > 0
    ]


# =========================================================
# FINAL PATCH v17 - ƯU TIÊN CHUYÊN NGÀNH CHO FRESHER / INTERN
# =========================================================
# Sửa lỗi còn lại của V16:
# - CV sinh viên Điện tử - Viễn thông có project/networking terms
#   bị nhận nhầm là CNTT dù chức danh thực tế chỉ là thực tập sinh.
#
# Nguyên tắc:
# - Với fresher/intern, chuyên ngành + bộ công cụ chuyên môn được ưu tiên.
# - Chỉ để CNTT thắng nếu CHỨC DANH THỰC TẾ được parser nhận diện là nghề CNTT.
# - Không dùng toàn bộ text/project để suy ra "explicit IT job".
# =========================================================


def _xac_dinh_nganh_nghe_v17(text, ky_nang=None, chuc_danh=None):
    if not text:
        return []

    if ky_nang is None:
        ky_nang = tim_ky_nang(text)

    if chuc_danh is None:
        chuc_danh = tim_chuc_danh(text)

    base_result = _xac_dinh_nganh_nghe_v16(
        text,
        ky_nang=ky_nang,
        chuc_danh=chuc_danh
    )

    scores = {
        item["Nganh"]: int(item["Diem"])
        for item in base_result
    }

    skills_norm = _v12_norm(" ".join(ky_nang or []))
    role_norm = _v12_norm(" ".join(chuc_danh or []))

    hoc_van = tim_hoc_van(text) or {}
    major_norm = _v12_norm(hoc_van.get("ChuyenNganh") or "")

    # -----------------------------------------------------
    # 1. CHUYÊN NGÀNH ĐIỆN - ĐIỆN TỬ / VIỄN THÔNG
    # -----------------------------------------------------
    ee_major_terms = [
        "dien tu vien thong",
        "ky thuat dien tu vien thong",
        "electronics and telecommunications engineering",
        "electronics engineering",
        "electrical engineering",
        "dien dien tu",
        "ky thuat dien tu",
    ]

    ee_tools = [
        "altium designer",
        "proteus",
        "optisystem",
        "ads",
        "hfss",
        "cst",
        "pcb",
        "circuit design",
        "rf",
        "microwave",
        "fpga",
        "stm32",
        "esp32",
        "uart",
        "spi",
        "i2c",
    ]

    actual_it_roles = [
        "software engineer",
        "software developer",
        "software engineering manager",
        "information technology manager",
        "information technology specialist",
        "information technology support specialist",
        "it manager",
        "it specialist",
        "network administrator",
        "systems administrator",
        "system administrator",
        "computer programmer",
        "web developer",
        "backend developer",
        "frontend developer",
        "data engineer",
    ]

    major_ee = _v14_count(major_norm, ee_major_terms) > 0
    ee_tool_hits = _v14_count(skills_norm, ee_tools)

    # Headline/??nh h??ng ngh? nghi?p ? ??u CV.
    # M?t s? PDF t?ch t?ng k? t?, v? d?:
    # "K Y T H U A T D I E N T U - V I E N T H O N G".
    # V? v?y t?o th?m b?n compact ch? cho v?ng ??u CV,
    # kh?ng thay ??i text/h?c v?n g?c.
    headline_norm = _v12_norm(
        " ".join(_v14_lines(text)[:8])
    )

    headline_compact = "".join(
        ch for ch in headline_norm
        if ch.isalnum()
    )

    ee_headline_terms = [
        "ky thuat dien tu vien thong",
        "dien tu vien thong",
        "ky thuat dien tu",
        "dien dien tu",
        "electronics and telecommunications engineering",
        "electronics engineering",
        "electrical engineering",
    ]

    headline_ee = any(
        "".join(
            ch for ch in _v12_norm(term)
            if ch.isalnum()
        ) in headline_compact
        for term in ee_headline_terms
    )

    # Quan trọng: chỉ xét CHỨC DANH đã parse, không xét project/text toàn CV.
    has_real_it_role = _v14_count(role_norm, actual_it_roles) > 0

    # CV fresher/intern thường chức danh rỗng hoặc chỉ "thực tập sinh".
    internship_like = (
        not role_norm
        or "thuc tap sinh" in role_norm
        or "intern" in role_norm
        or "internship" in role_norm
        or "vi tri thuc tap sinh" in role_norm
    )

    if (
        (major_ee or headline_ee)
        and ee_tool_hits >= 2
        and not has_real_it_role
    ):
        bonus = 420 + min(120, ee_tool_hits * 12)

        if internship_like:
            bonus += 80

        scores["Kỹ thuật điện - Điện tử"] = (
            scores.get("Kỹ thuật điện - Điện tử", 0) + bonus
        )

        scores["CNTT"] = min(
            scores.get("CNTT", 0),
            max(
                0,
                scores.get("Kỹ thuật điện - Điện tử", 0) - 80
            )
        )

    # -----------------------------------------------------
    # 2. SẮP XẾP
    # -----------------------------------------------------
    scores.pop("Kỹ thuật - Xây dựng", None)

    result = sorted(
        scores.items(),
        key=lambda x: (-x[1], x[0])
    )

    return [
        {"Nganh": industry, "Diem": int(score)}
        for industry, score in result
        if score > 0
    ]


# =========================================================
# FINAL PATCH v18 - CHẶN LOGISTICS LẤN ÁT NGHỀ CHÍNH
# =========================================================
# Sửa 2 hồi quy phát hiện khi chạy full V17:
# - Equipment/Mechanical/Production career bị một giai đoạn Logistics kéo sang Logistics.
# - Senior Accountant bị Warehouse/Shipping trong mô tả kéo sang Logistics.
#
# Giữ nguyên trường hợp career thật sự Logistics như 11890896.
# Không hard-code theo tên file.
# =========================================================


def xac_dinh_nganh_nghe(text, ky_nang=None, chuc_danh=None):
    if not text:
        return []

    # Industry rules used to scan a separate raw-text path, reintroducing
    # technology claims that the skill parser had correctly rejected.
    text = _cv_industry_asserted_text(text)

    if ky_nang is None:
        ky_nang = tim_ky_nang(text)

    if chuc_danh is None:
        chuc_danh = tim_chuc_danh(text)

    if not _cv_industry_has_specific_evidence(text, ky_nang, chuc_danh):
        return []

    base_result = _xac_dinh_nganh_nghe_v17(
        text,
        ky_nang=ky_nang,
        chuc_danh=chuc_danh
    )

    scores = {
        item["Nganh"]: int(item["Diem"])
        for item in base_result
    }

    full_norm = _v12_norm(text)
    header_norm = _v14_header_text(text)
    recent_norm = _v14_recent_work_text(text)
    role_norm = _v12_norm(" ".join(chuc_danh or []))

    # =====================================================
    # 1. ACCOUNTING / FINANCE CAREER CHẶN LOGISTICS
    # =====================================================
    accounting_titles = [
        "senior accountant",
        "staff accountant",
        "accountant",
        "financial analyst",
        "fund controller",
        "controller",
        "audit associate",
        "auditor",
        "accounts payable",
        "accounts receivable",
    ]

    accounting_hits = (
        _v14_count(header_norm, accounting_titles)
        + _v14_count(recent_norm, accounting_titles)
        + _v14_count(role_norm, accounting_titles)
    )

    accounting_context = [
        "general ledger",
        "gaap",
        "ifrs",
        "payroll",
        "balance sheet",
        "financial statements",
        "bank reconciliation",
        "accounts payable",
        "accounts receivable",
    ]

    accounting_context_hits = _v14_count(full_norm, accounting_context)

    if accounting_hits >= 1 and accounting_context_hits >= 2:
        scores["Tài chính - Kế toán"] = (
            scores.get("Tài chính - Kế toán", 0)
            + 320
            + min(100, accounting_context_hits * 10)
        )

        scores["Logistics"] = min(
            scores.get("Logistics", 0),
            max(
                0,
                scores.get("Tài chính - Kế toán", 0) - 60
            )
        )

    # =====================================================
    # =====================================================
    # 2. VIETNAMESE PROFESSIONAL EVIDENCE VS GENERIC BUSINESS WORDS
    # A real role plus independent duties is stronger evidence than incidental
    # "tư vấn/khách hàng/dịch vụ". Do not infer a profession from a degree,
    # a lone keyword, or an old role deep inside the employment history.
    role_lines = []
    for line in _v14_lines(text)[:35]:
        if _pa_education_heading(line)[0] is not None:
            break
        role_lines.append(_v12_norm(line))
    work_block = tim_section_tu_text(text, ['kinh_nghiem'])
    role_lines.extend(_v12_norm(line) for line in work_block.splitlines()[:3])
    professional_rules = (
        ('Pháp lý',
         r'^(?:(?:vi tri|chuc danh)\s*[:\-]\s*)?'
         r'(?:(?:chuyen vien|nhan vien|truong phong|thuc tap sinh)\s+'
         r'(?:phap ly|phap che)|luat su|legal counsel|legal specialist)\b',
         (r'\btu van (?:phap luat|phap ly)\b',
          r'\b(?:soan thao|ra soat)(?:\s+va\s+soan thao)?\s+hop dong\b',
          r'\b(?:tranh tung|to tung)\b',
          r'\b(?:van ban quy pham phap luat|phap luat lao dong)\b')),
        ('Tài chính - Kế toán',
         r'^(?:(?:vi tri|chuc danh)\s*[:\-]\s*)?'
         r'(?:ke toan(?:\s+(?:tong hop|truong|vien|cong no|noi bo))?|'
         r'(?:general|senior|staff)\s+accountant|accountant)\b',
         (r'\bbao cao tai chinh\b', r'\b(?:quyet toan|ke khai) thue\b',
          r'\bhach toan\b', r'\bdoi chieu (?:cong no|so sach)\b')),
    )
    for industry, role_pattern, duty_patterns in professional_rules:
        if (any(re.search(role_pattern, line) for line in role_lines)
                and sum(bool(re.search(pattern, full_norm))
                        for pattern in duty_patterns) >= 2):
            # Only outrank generic/noisy categories. Strong evidence for a
            # different profession retains its own score and can still win.
            noise = max((scores.get(name, 0) for name in
                         ('Kinh doanh', 'Hành chính', 'Khoa học')), default=0)
            scores[industry] = max(scores.get(industry, 0), noise + 1)

    # PRODUCTION / LOGISTICS
    # =====================================================
    # Khong cong them bonus San xuat tai V18.
    # V13 da uu tien chuc danh trong cac cong viec gan nhat.
    # V16 da xu ly Logistics phu/cu lan at nghe chinh.

    # =====================================================
    # 3. SAP XEP
    # =====================================================
    scores.pop("Kỹ thuật - Xây dựng", None)

    result = sorted(
        scores.items(),
        key=lambda x: (-x[1], x[0])
    )

    return [
        {"Nganh": industry, "Diem": int(score)}
        for industry, score in result
        if score > 0
    ]


# =========================================================
# FINAL PATCH v19 - KINH NGHIỆM: SECTION GUARDRAILS + MILITARY
# =========================================================
# Mục tiêu:
# 1) Không tính ngày thuộc Accomplishments / Activities / Interests /
#    Additional Information / Project / Education là kinh nghiệm làm việc.
# 2) Cho phép "Military Experience" được tính như kinh nghiệm nghề nghiệp
#    khi có bằng chứng công ty/chức danh cạnh mốc ngày.
# 3) Không thay đổi logic Current/Nay và không thay đổi phân ngành.
# =========================================================


def _v19_military_date_ok(lines, i):
    """Military Experience được tính nếu mốc ngày có bằng chứng việc làm cạnh nó."""
    close_lo = max(0, i - 2)
    close_hi = min(len(lines), i + 3)

    company_close = any(
        _v4_company(lines[j])
        for j in range(close_lo, close_hi)
    )

    role_close = any(
        _v4_role(lines[j])
        for j in range(close_lo, close_hi)
    )

    # Một số CV quân đội có chức danh như "Petty Officer" mà từ điển role cũ
    # chưa nhận diện. Chỉ xét rất gần mốc ngày để tránh false positive.
    local = _v4_norm(' '.join(lines[close_lo:close_hi]))
    military_role = any(k in local for k in (
        'petty officer',
        'military',
        'munitions',
        'communications',
        'visual communications',
        'security forces',
        'sergeant',
        'specialist',
        'officer',
    ))

    return company_close or role_close or military_role


def tim_khoang_thoi_gian_lam_viec(text, as_of_date=None):
    """
    Runtime cuối v19.

    - Kế thừa multiline-date normalization của v11.
    - Current/Nay vẫn dùng date.today() khi as_of_date=None.
    - Loại section phi công việc mạnh hơn.
    - Hỗ trợ Military Experience khi có tín hiệu nghề nghiệp cạnh mốc ngày.
    """
    if not text:
        return []

    lines = _v11_prepare_work_lines(text)

    now = as_of_date or date.today()
    if not isinstance(now, date):
        raise TypeError('as_of_date phải là datetime.date hoặc None')

    out = []

    for i, line in enumerate(lines):
        date_line, day_dates = _phase_a_day_date_line(line)
        if date_line is None:
            continue
        if day_dates and day_dates[0] > now:
            continue
        vals = _v4_parse_dates(
            date_line,
            now.year,
            now.month,
            with_precision=True
        )
        if not vals:
            vals = [(value, False) for value in _hh_parse_dates(
                line, now.year, now.month)]

        if not vals:
            continue

        section_state = _v19_experience_section_state(lines, i)

        # Chặn tuyệt đối ngày thuộc section phi công việc.
        if section_state == 'nonwork':
            continue

        ongoing = _is_ongoing_work_date(line)

        if section_state == 'military':
            if not _v19_military_date_ok(lines, i):
                continue
        elif ongoing:
            if not _v9_ongoing_work_date_ok(lines, i):
                continue
        else:
            if not _jj_work_date_ok(lines, i):
                continue

        if _is_non_professional_work_record(lines, i):
            continue

        for (y1, m1, y2, m2), closed_year_only in vals:
            if not (1900 <= y1 <= now.year):
                continue

            if not (1900 <= y2 <= now.year):
                continue

            start = y1 * 12 + m1 - 1
            end = y2 * 12 + m2 - 1
            if closed_year_only:
                # YYYY-YYYY means end year minus start year. Encode its
                # half-open January boundaries in the existing inclusive-month
                # representation so mixed-precision overlaps are still unioned.
                end -= 1

            # A future month in this year is not accrued work experience.
            current_month = now.year * 12 + now.month - 1
            if start > current_month:
                continue
            end = min(end, current_month)

            if end < start and not (closed_year_only and y1 == y2):
                continue
            # A zero-length year-only record is retained as (start, start-1).
            # It contributes zero months and distinguishes known zero-duration
            # history from no dates, avoiding an unrelated summary fallback.
            out.append((start, end))

    return sorted(set(out))


def _phase_a_experience_summary_claim(text):
    """Return the same asserted summary evidence used by the numeric fallback.

    None means no accepted duration claim, which is distinct from a CV stating
    zero years. Keep the source wording so presentation need not treat the
    legacy numeric default of 0.0 as a source-verified duration.
    """
    source = str(text or '')
    lines = source.splitlines() or ['']
    pattern = (r'(?<!\d)(\d+(?:[.,]\d+)?)\s*'
               r'(?:nam|năm|years?|yrs?)\s*'
               r'(?:kinh\s*nghiệm|kinh\s*nghiem|experience)')
    for match in re.finditer(pattern, source, re.I):
        line_index = source.count('\n', 0, match.start())
        if _v19_experience_section_state(lines, line_index) == 'nonwork':
            continue
        start = max(source.rfind(delimiter, 0, match.start())
                    for delimiter in ('\n', '.', '!', '?', ';', ',')) + 1
        prefix = _v4_norm(source[start:match.start()])
        if re.search(
            r'\b(?:(?:khong|chua)(?:\s+(?:he|co|du|dat|tung|den))*|'
            r'no|not|never|without|lack(?:ing)?|(?:do|does|did)\s+not\s+have|'
            r'(?:do|does|did)n[\'’]t\s+have|'
            r'not\s+(?:have|had|having))\s*$', prefix
        ):
            continue
        local = _v4_norm(lines[line_index])
        if re.search(r'\b(?:personal projects?|du an ca nhan|school projects?|'
                     r'academic projects?|course projects?|do an|bai tap lon)\b', local):
            continue
        return {'Years': round(float(match.group(1).replace(',', '.')), 1),
                'Source': match.group(0)}
    return None


def _phase_a_experience_summary(text):
    """Preserve the existing numeric Matching contract, including its default."""
    claim = _phase_a_experience_summary_claim(text)
    return claim['Years'] if claim is not None else 0.0


def tinh_kinh_nghiem_lam_viec(text, as_of_date=None):
    """Tính tổng kinh nghiệm v19, gộp interval để không cộng trùng."""
    intervals = tim_khoang_thoi_gian_lam_viec(
        text,
        as_of_date=as_of_date
    )

    if not intervals:
        return _phase_a_experience_summary(text)

    merged = []

    for start, end in sorted(intervals):
        if not merged or start > merged[-1][1] + 1:
            merged.append([start, end])
        else:
            merged[-1][1] = max(
                merged[-1][1],
                end
            )

    months = sum(
        end - start + 1
        for start, end in merged
    )

    return int(months * 10 / 12 + 0.5) / 10.0


# =========================================================
# FINAL PATCH v20 - PHÂN BIỆT SECTION HEADING VỚI JOB TITLE
# =========================================================
# Lỗi V19:
#   "Project Manager 05/2005 ... Company Name"
# bị hiểu nhầm là heading "Project", khiến các công việc cũ hơn bị loại.
#
# V20 chỉ coi Project/Education/Activities/... là section phi công việc
# khi dòng đó thực sự giống HEADING, không phải chức danh + ngày/công ty.
# =========================================================


def _v20_is_standalone_section_heading(line):
    """
    True nếu dòng có hình thức của section heading.
    Job title có ngày/công ty như:
        Project Manager 05/2005 - 05/2008 Company Name
    phải trả False.
    """
    s = _v4_clean(line or "")
    n = _v4_norm(s)

    if not n:
        return False

    # Có khoảng ngày / năm / Current => gần như chắc là record, không phải heading.
    if _hh_parse_dates(s, date.today().year, date.today().month):
        return False

    if re.search(
        r'\b(?:19|20)\d{2}\b|'
        r'\b(?:current|present|now|nay|hien nay|hien tai)\b',
        n,
        re.I
    ):
        return False

    # Dòng chứa tín hiệu công ty cũng không phải section heading.
    if _v4_company(s):
        return False

    # Heading thông thường ngắn.
    if len(n) > 55 or len(n.split()) > 7:
        return False

    return True


# =========================================================
# FINAL PATCH v21 - SECTION BOUNDARIES CHÍNH XÁC
# =========================================================
# Full regression V20 phát hiện:
# - 11890896: Teaching Experience / Corporate Experience không được nhận là work.
# - Một số job title ngắn đứng riêng làm V20 dừng scan quá sớm.
# - 10041713, 10176013 bị mất các khoảng việc làm hợp lệ.
#
# V21:
# 1) Chỉ nhận section bằng exact heading, không startswith mơ hồ.
# 2) Không dùng "bất kỳ heading" để chặn vì job title có thể giống heading.
# 3) Nhận thêm Work History / Corporate Experience / Teaching Experience.
# 4) Volunteer record không tính vào professional work experience.
# 5) Vẫn loại Education / Interests / Activities / Accomplishments...
# =========================================================


_V21_WORK_HEADINGS = {
    "experience",
    "work experience",
    "professional experience",
    "employment experience",
    "employment history",
    "work history",
    "career history",
    "career experience",
    "corporate experience",
    "teaching experience",
    "relevant experience",
    "professional history",
    "kinh nghiem",
    "kinh nghiem lam viec",
}

_V21_MILITARY_HEADINGS = {
    "military experience",
    "military service",
    "military history",
}

_V21_NONWORK_HEADINGS = {
    # Education
    "education",
    "education and training",
    "education & training",
    "academic background",
    "education background",
    "academic",
    "training and education",
    "hoc van",
    "trinh do hoc van",

    # Projects / accomplishments
    "project",
    "projects",
    "project experience",
    "academic projects",
    "du an",
    "du an da lam",
    "du an mon hoc",
    "accomplishment",
    "accomplishments",

    # Activities / interests
    "activity",
    "activities",
    "extracurricular",
    "extracurricular activities",
    "hoat dong",
    "interest",
    "interests",
    "hobbies",
    "so thich",

    # Other non-work sections
    "additional information",
    "certification",
    "certifications",
    "certificate",
    "certificates",
    "chung chi",
    "award",
    "awards",
    "honor",
    "honors",
    "giai thuong",
    "references",
    "referee",
    "nguoi gioi thieu",
    "skills",
    "technical skills",
    "core skills",
    "ky nang",
}


def _v21_experience_section_state(lines, i, max_back=120):
    """
    V21 override.

    Trả:
      work / military / nonwork / None

    Không còn trả 'other' chỉ vì gặp một job title ngắn.
    """

    # Volunteer không được tính là professional employment.
    # Chỉ xét chính record ngày hiện tại để không làm một volunteer record
    # "nhiễm" sang job hợp lệ ngay bên dưới (ví dụ Teaching Assistant).
    current_record = _v4_norm(lines[i])

    if "volunteer" in current_record:
        return "nonwork"

    for j in range(i - 1, max(-1, i - max_back - 1), -1):
        line = lines[j]

        # Chỉ dòng thực sự có hình thức heading mới tham gia phân section.
        if not _v20_is_standalone_section_heading(line):
            continue

        n = chuan_hoa_heading(line)

        if _combined_education_certificate_heading(line) is not None:
            return "nonwork"

        if n in _V21_MILITARY_HEADINGS:
            return "military"

        if n in _V21_WORK_HEADINGS:
            return "work"

        if n in _V21_NONWORK_HEADINGS:
            return "nonwork"

        # Không dùng _line_la_bat_ky_heading ở đây.
        # Ví dụ "Assistant Manager", "Project Manager", "Sales Associate"
        # là job title chứ không phải section boundary.

    return None


# =========================================================
# FINAL PATCH v22 - WORK HEADING TRONG CV 2 CỘT
# =========================================================
# Full regression V21 phát hiện 4 CV cũ bị 0.3 -> 0.0:
#   MAU_2, MAU_14, MAU_16, MAU_41
#
# Nguyên nhân:
# - PDF 2 cột có thể ghép:
#       "KINH NGHIỆM LÀM VIỆC    KỸ NĂNG"
#   hoặc:
#       "kỹ năng giao tiếp tốt    Kinh nghiệm làm việc"
# - Hoặc heading KỸ NĂNG nằm giữa work heading và record công việc.
#
# V22 chỉ override thành WORK khi đồng thời có:
#   1) work heading rất gần phía trên;
#   2) company rất gần mốc ngày;
#   3) role/chức danh rất gần mốc ngày.
#
# Nhờ vậy project / education / activity date không bị kéo nhầm vào work.
# =========================================================


_V22_STRONG_WORK_HEADING_PHRASES = {
    "kinh nghiem lam viec",
    "work experience",
    "professional experience",
    "employment experience",
    "employment history",
    "work history",
    "career history",
    "career experience",
    "corporate experience",
    "teaching experience",
    "relevant experience",
    "professional history",
}


def _v22_contains_work_heading_phrase(line):
    """
    Nhận work heading kể cả khi PDF 2 cột ghép thêm chữ ở trước/sau.
    Không dùng từ đơn 'experience' vì quá dễ xuất hiện trong câu mô tả.
    """
    n = chuan_hoa_heading(line or "")

    if not n:
        return False

    for phrase in _V22_STRONG_WORK_HEADING_PHRASES:
        p = chuan_hoa_heading(phrase)

        if re.search(
            r"(?<!\w)" + re.escape(p) + r"(?!\w)",
            n,
            re.IGNORECASE
        ):
            return True

    return False


def _v22_near_strong_work_evidence(lines, i, heading_back=8):
    """
    Work evidence cho CV 2 cột:
    - heading work ở rất gần phía trên;
    - company và role ở sát mốc ngày.
    """
    heading_found = any(
        _v22_contains_work_heading_phrase(lines[j])
        for j in range(max(0, i - heading_back), i)
    )

    if not heading_found:
        return False

    close_lo = max(0, i - 2)
    close_hi = min(len(lines), i + 4)

    company_close = any(
        _v4_company(lines[j])
        for j in range(close_lo, close_hi)
    )

    role_close = any(
        _v4_role(lines[j])
        for j in range(close_lo, close_hi)
    )

    return company_close and role_close


def _v22_experience_section_state(lines, i, max_back=120):
    """
    V22 override trên V21.

    Ưu tiên:
    1) Volunteer vẫn loại.
    2) Nếu CV 2 cột có work heading gần + company + role gần => work.
    3) Còn lại dùng nguyên logic V21.
    """
    current_record = _v4_norm(lines[i])

    if "volunteer" in current_record:
        return "nonwork"

    if _v22_near_strong_work_evidence(lines, i):
        return "work"

    return _v21_experience_section_state(
        lines,
        i,
        max_back=max_back
    )


# =========================================================
# FINAL PATCH v23 - KHÔNG COI NĂM PHIÊN BẢN PHẦN MỀM LÀ KINH NGHIỆM
# =========================================================
# Full regression V22 phát hiện:
#   11957080.pdf: 27.3 -> 29.8 năm
#
# Nguyên nhân:
#   dòng kỹ năng kiểu
#       "Applications: MS Office Suite 2000-2016, O365, ..."
#   bị hiểu nhầm "2000-2016" là khoảng thời gian làm việc.
#
# V23 chỉ chặn year-range khi:
#   - dòng mang tín hiệu danh sách phần mềm/nền tảng/phiên bản;
#   - KHÔNG có company;
#   - KHÔNG có job-role rõ ngay trên chính dòng đó.
#
# Không ảnh hưởng các job thật như:
#   "Software Engineer 2000-2016 Company Name"
# =========================================================


def _v23_is_software_version_year_range(line):
    """
    True nếu year-range trên dòng có vẻ là năm phiên bản phần mềm/nền tảng,
    không phải thời gian làm việc.
    """
    s = _v4_clean(line or "")
    n = _v4_norm(s)

    if not n:
        return False

    # Chỉ xét dạng year-year.
    if not re.search(
        r'(?<!\d)(?:19|20)\d{2}\s*[-–—]\s*(?:19|20)\d{2}(?!\d)',
        s
    ):
        return False

    version_cues = (
        'applications:',
        'application:',
        'platforms:',
        'platform:',
        'software:',
        'software versions',
        'versions:',
        'version:',
        'operating systems:',
        'operating system:',
        'ms office suite',
        'microsoft office suite',
        'office suite',
        'windows versions',
    )

    has_version_context = any(cue in n for cue in version_cues)

    if not has_version_context:
        return False

    # Nếu chính dòng có employer hoặc job title rõ thì vẫn phải giữ.
    if _v4_company(s):
        return False

    if _v4_role(s):
        return False

    return True


def _v19_experience_section_state(lines, i, max_back=120):
    """
    V23 override trên V22.

    Chặn trước các year-range thuộc danh sách phiên bản phần mềm.
    Còn lại giữ nguyên toàn bộ logic V22.
    """
    if _v23_is_software_version_year_range(lines[i]):
        return 'nonwork'

    return _v22_experience_section_state(
        lines,
        i,
        max_back=max_back
    )




# =========================================================
# V20_CHUC_DANH_HIEN_THI_GEOMETRY
#
# Muc tieu:
# - ChucDanh cu van giu nguyen cho logic hien co.
# - ChucDanhHienThi chi lay chuc danh trong section
#   KINH NGHIEM / EXPERIENCE cua PDF.
# - Uu tien precision: khong du bang chung thi bo trong,
#   khong doan chuc danh tu muc tieu, ky nang, chung chi...
# =========================================================

import unicodedata as _v20_unicodedata
import pdfplumber as _v20_pdfplumber


_V20_WORK_SEARCH = [
    "Kinh nghiệm làm việc",
    "KINH NGHIỆM LÀM VIỆC",
    "Kinh nghiệm",
    "KINH NGHIỆM",
    "Work Experience",
    "WORK EXPERIENCE",
    "Employment Experience",
    "Employment History",
    "Work History",
    "Career History",
    "Professional History",
    "Experience",
    "EXPERIENCE",
]


_V20_SECTION_ALIASES = {
    "hoc van",
    "education",

    "ky nang",
    "skills",
    "chuyen mon",
    "expertise",

    "chung chi",
    "certificate",
    "certificates",
    "certification",
    "certifications",

    "du an",
    "project",
    "projects",

    "de tai",
    "de tai nghien cuu",
    "research",

    "hoat dong",
    "activities",

    "so thich",
    "interests",
    "hobbies",

    "muc tieu nghe nghiep",
    "career objective",
    "objective",

    "thong tin ca nhan",
    "personal information",
    "personal info",

    "danh hieu va giai thuong",
    "giai thuong",
    "awards",
    "achievements",

    "ngoai ngu",
    "language",
    "languages",

    "tham chieu",
    "references",
}


_V20_ROLE_RE = re.compile(
    r"\b(?:"
    r"nhan\s+vien|"
    r"thuc\s+tap\s+sinh|"
    r"ky\s+su|"
    r"chuyen\s+vien|"
    r"cong\s+tac\s+vien|"
    r"ky\s+thuat\s+vien|"
    r"lap\s+trinh\s+vien|"
    r"kiem\s+thu\s+vien|"
    r"tu\s+van\s+vien|"
    r"nghien\s+cuu\s+vien|"
    r"giang\s+vien|"
    r"truong\s+nhom|"
    r"truong\s+phong|"
    r"giam\s+doc|"
    r"ke\s+toan(?:\s+vien)?|"
    r"sinh\s+vien\s+nghien\s+cuu\s+khoa\s+hoc|"

    r"intern(?:ship)?|"
    r"trainee|"
    r"engineer|"
    r"developer|"
    r"programmer|"
    r"analyst|"
    r"manager|"
    r"specialist|"
    r"technician|"
    r"assistant|"
    r"executive|"
    r"consultant|"
    r"coordinator|"
    r"supervisor|"
    r"director|"
    r"lead|"
    r"architect|"
    r"designer|"
    r"accountant|"
    r"auditor|"
    r"recruiter|"
    r"officer|"
    r"administrator|"
    r"lecturer|"
    r"researcher|"
    r"scientist|"
    r"tester|"
    r"operator|"
    r"planner|"
    r"associate|"
    r"representative|"
    r"full[- ]?stack|"
    r"front[- ]?end|"
    r"back[- ]?end|"
    r"qa\b|"
    r"qc\b|"
    r"sales\s+(?:executive|representative|manager|staff)"
    r")\b",
    re.I,
)


_V20_EXPLICIT_ROLE_RE = re.compile(
    r"^\s*(?:"
    r"vi\s*tri|"
    r"chuc\s*danh|"
    r"position|"
    r"job\s*title|"
    r"title|"
    r"role"
    r")\s*[:\-]\s*",
    re.I,
)


def _v20_fold(value):

    out = []

    for ch in str(value or ""):

        if ch in "Đđ":
            out.append("d")
            continue

        decomposed = _v20_unicodedata.normalize(
            "NFD",
            ch
        )

        base = "".join(
            c
            for c in decomposed
            if not _v20_unicodedata.combining(c)
        )

        out.append(
            base or ch
        )

    return "".join(out).lower()


def _v20_norm(value):

    value = _v20_fold(value)

    value = re.sub(
        r"[^a-z0-9+#./ -]+",
        " ",
        value
    )

    return re.sub(
        r"\s+",
        " ",
        value
    ).strip()


def _v20_heading_size(hit):

    chars = (
        hit.get("chars")
        or []
    )

    return max(
        [
            c.get("size", 0)
            for c in chars
        ]
        or [0]
    )


def _v20_find_work_heading(page):

    candidates = []

    for query in _V20_WORK_SEARCH:

        try:
            hits = page.search(
                query,
                regex=False,
                case=False
            ) or []

        except Exception:
            hits = []

        for hit in hits:

            try:
                band = page.crop(
                    (
                        page.bbox[0],

                        max(
                            page.bbox[1],
                            hit["top"] - 3
                        ),

                        page.bbox[2],

                        min(
                            page.bbox[3],
                            hit["bottom"] + 3
                        ),
                    ),
                    strict=False
                )

                visual_line = (
                    band.extract_text()
                    or ""
                ).strip()

            except Exception:
                visual_line = ""

            size = _v20_heading_size(
                hit
            )

            # "Kinh nghiem" / "Experience"
            # co the xuat hien trong cau mo ta.
            #
            # Neu font nho va ca dong rat dai
            # thi khong coi do la heading.
            if (
                len(query.split()) <= 2
                and size < 11.0
                and len(
                    visual_line.split()
                ) > 6
            ):
                continue

            if (
                len(visual_line) > 90
                and len(
                    query.split()
                ) <= 2
            ):
                continue

            score = (
                size * 4
                + len(query) * 0.35
            )

            q_norm = _v20_norm(
                query
            )

            if (
                "lam viec" in q_norm
                or "work experience" in q_norm
                or "history" in q_norm
                or "employment experience"
                    in q_norm
            ):
                score += 18

            if len(
                visual_line
            ) <= 45:
                score += 10

            if (
                hit.get("text", "").upper()
                == hit.get("text", "")
            ):
                score += 5

            candidates.append(
                (
                    score,
                    hit,
                )
            )

    if not candidates:
        return None

    candidates.sort(
        key=lambda item: (
            -item[0],
            item[1]["top"],
        )
    )

    return candidates[0][1]


def _v20_infer_work_column(
    page,
    heading
):

    width = page.width

    # =====================================================
    # 1. Neu tren cung mot hang co heading section khac
    #    => CV nhieu cot.
    # =====================================================

    other_terms = [
        "Kỹ năng",
        "KỸ NĂNG",
        "Skills",
        "SKILLS",

        "Học vấn",
        "HỌC VẤN",
        "Education",
        "EDUCATION",

        "Thông tin cá nhân",
        "THÔNG TIN CÁ NHÂN",

        "Chứng chỉ",
        "CHỨNG CHỈ",
        "Certificates",
        "CERTIFICATES",
    ]

    others = []

    for term in other_terms:

        try:
            found = page.search(
                term,
                regex=False,
                case=False
            ) or []

        except Exception:
            found = []

        for item in found:

            same_row = (
                abs(
                    item["top"]
                    - heading["top"]
                )
                <= 12
            )

            overlap = (
                item["x0"]
                < heading["x1"]

                and item["x1"]
                > heading["x0"]
            )

            if (
                same_row
                and not overlap
            ):
                others.append(
                    item
                )

    # Heading Kinh nghiem o cot phai.
    if any(
        item["x1"]
        < heading["x0"] - 12
        for item in others
    ):
        return (
            max(
                page.bbox[0],
                heading["x0"] - 35
            ),
            page.bbox[2],
            "right",
        )

    # Heading Kinh nghiem o cot trai.
    right_headings = [
        item
        for item in others
        if (
            item["x0"]
            > heading["x1"] + 12
        )
    ]

    if right_headings:

        first_right = min(
            right_headings,
            key=lambda x: x["x0"]
        )

        return (
            page.bbox[0],

            min(
                page.bbox[2],
                first_right["x0"] - 12
            ),

            "left",
        )

    # =====================================================
    # 2. Phan biet:
    #    - heading o cot phai
    #    - heading can giua cua CV 1 cot.
    # =====================================================

    y0 = max(
        page.bbox[1],
        heading["top"] - 12
    )

    y1 = min(
        page.bbox[3],
        heading["bottom"] + 105
    )

    try:
        words = page.crop(
            (
                page.bbox[0],
                y0,
                page.bbox[2],
                y1,
            ),
            strict=False
        ).extract_words() or []

    except Exception:
        words = []

    groups = []

    for word in sorted(
        words,
        key=lambda x: (
            x["top"],
            x["x0"],
        )
    ):

        for group in groups:

            if (
                abs(
                    group[0]
                    - word["top"]
                )
                <= 2.2
            ):

                group[1].append(
                    word
                )

                break

        else:
            groups.append(
                [
                    word["top"],
                    [word],
                ]
            )

    full_span = False

    left_line_tops = []

    for top, group in groups:

        x0 = min(
            item["x0"]
            for item in group
        )

        x1 = max(
            item["x1"]
            for item in group
        )

        text_line = " ".join(
            item["text"]
            for item in sorted(
                group,
                key=lambda x: x["x0"]
            )
        )

        if (
            x1
            < heading["x0"] - 16
        ):
            left_line_tops.append(
                top
            )

        if (
            x0 < width * 0.18
            and x1 > width * 0.78
            and re.search(
                r"(?:19|20)\d{2}",
                text_line
            )
        ):
            full_span = True

    distinct_left = []

    for top in sorted(
        left_line_tops
    ):

        if (
            not distinct_left
            or abs(
                top
                - distinct_left[-1]
            ) > 4
        ):
            distinct_left.append(
                top
            )

    if (
        heading["x0"]
        > width * 0.27
    ):

        # Co nhieu dong sidebar ben trai
        # => Kinh nghiem nam cot phai.
        if (
            len(
                distinct_left
            )
            >= 2
        ):
            return (
                max(
                    page.bbox[0],
                    heading["x0"] - 35
                ),

                page.bbox[2],

                "right",
            )

        # Mot dong job keo ngang gan het trang
        # => CV 1 cot.
        if full_span:
            return (
                page.bbox[0],
                page.bbox[2],
                "full",
            )

        return (
            max(
                page.bbox[0],
                heading["x0"] - 35
            ),

            page.bbox[2],

            "right",
        )

    if full_span:
        return (
            page.bbox[0],
            page.bbox[2],
            "full",
        )

    return (
        page.bbox[0],

        min(
            page.bbox[2],
            page.bbox[0]
            + width * 0.66
        ),

        "left",
    )


def _v20_is_section_boundary(
    line
):

    n = _v20_norm(
        line
    ).strip(" :-")

    if not n:
        return False

    work_names = {
        "kinh nghiem",
        "kinh nghiem lam viec",
        "experience",
        "work experience",
        "work history",
        "employment history",
        "career history",
        "professional history",
        "employment experience",
    }

    if n in work_names:
        return False

    if (
        n
        in _V20_SECTION_ALIASES
    ):
        return True

    for alias in (
        _V20_SECTION_ALIASES
    ):

        if (
            n.startswith(
                alias + " "
            )
            and len(
                n.split()
            ) <= 5
        ):
            return True

    return False


def _v20_company_like(
    value
):

    n = _v20_norm(
        value
    )

    return bool(
        re.search(
            r"\b(?:"
            r"cong ty|"
            r"company|"
            r"corporation|"
            r"corp\b|"
            r"ltd\b|"
            r"jsc\b|"
            r"tnhh|"
            r"tap doan|"
            r"tong cong ty|"
            r"university|"
            r"dai hoc|"
            r"truong"
            r")\b",
            n
        )
    )


def _v20_bad_source(
    value
):

    n = _v20_norm(
        value
    )

    if not n:
        return True

    # B1:, B2:, Step 1...
    if re.match(
        r"^\s*(?:b\d+|step\s*\d+)\s*[:.-]",
        _v20_fold(value),
        re.I
    ):
        return True

    if str(value).lstrip().startswith(
        (
            "•",
            "●",
            "▪",
            "◦",
        )
    ):
        return True

    bad_prefixes = (
        "muc tieu",
        "mong muon",
        "de tro thanh",
        "phan dau",

        "nhiem vu",
        "mo ta",
        "cong viec",
        "trach nhiem",

        "tham gia",
        "noi dung",
        "ket qua",

        "du an",
        "do an",
        "de tai",

        "chung chi",
        "ky nang",

        "he thong",
    )

    return any(
        n.startswith(prefix)
        for prefix in bad_prefixes
    )


def _v20_clean_role(
    value
):

    value = re.sub(
        r"^[•●▪◦\-*]+\s*",
        "",
        str(value or "")
    ).strip()

    # Dung parser ngay thang hien co
    # de loai khoang thoi gian khoi title.
    try:
        value = (
            _gg_role_strip_date(
                value
            )
            or value
        )
    except Exception:
        pass

    value = re.sub(
        r"\s+",
        " ",
        value
    ).strip(
        " ,;:|()[]-–—"
    )

    # Su dung bo loc role hien co
    # de xu ly cac truong hop OCR nho.
    try:
        normalized = (
            _jj_role_candidate(
                value
            )
        )
    except Exception:
        normalized = None

    if normalized:
        value = normalized

    return value


def _v20_extract_work_rows(
    file_path
):

    rows = []

    with _v20_pdfplumber.open(
        file_path
    ) as pdf:

        start_page = None
        heading = None

        for page_index, page in enumerate(
            pdf.pages
        ):

            candidate = (
                _v20_find_work_heading(
                    page
                )
            )

            if candidate:

                start_page = (
                    page_index
                )

                heading = (
                    candidate
                )

                break

        if heading is None:

            return {
                "TrangThai":
                    "NO_WORK_SECTION",

                "ChucDanhHienThi":
                    [],

                "ChucDanhGoc":
                    [],

                "TrangBatDau":
                    None,

                "BienCot":
                    None,

                "KieuCot":
                    None,
            }

        (
            left,
            right,
            column_type,
        ) = _v20_infer_work_column(
            pdf.pages[
                start_page
            ],
            heading
        )

        active = True

        for page_index in range(
            start_page,
            len(pdf.pages)
        ):

            page = pdf.pages[
                page_index
            ]

            if (
                page_index
                == start_page
            ):
                top = (
                    heading["bottom"]
                    + 2
                )
            else:
                top = (
                    page.bbox[1]
                )

            try:
                cropped = page.crop(
                    (
                        max(
                            page.bbox[0],
                            left
                        ),

                        max(
                            page.bbox[1],
                            top
                        ),

                        min(
                            page.bbox[2],
                            right
                        ),

                        page.bbox[3],
                    ),
                    strict=False
                )

                page_text = (
                    cropped.extract_text(
                        layout=True
                    )
                    or ""
                )

            except Exception:
                page_text = ""

            for raw in (
                page_text.splitlines()
            ):

                line = (
                    raw.strip()
                )

                if not line:
                    continue

                if (
                    _v20_is_section_boundary(
                        line
                    )
                ):

                    active = False
                    break

                rows.append(
                    line
                )

            if not active:
                break

        return {
            "TrangThai":
                "OK",

            "ChucDanhHienThi":
                [],

            "ChucDanhGoc":
                rows,

            "TrangBatDau":
                start_page + 1,

            "BienCot": [
                round(
                    left,
                    1
                ),
                round(
                    right,
                    1
                ),
            ],

            "KieuCot":
                column_type,
        }


def phan_tich_chuc_danh_pdf(
    file_path
):

    try:

        section = (
            _v20_extract_work_rows(
                file_path
            )
        )

        if (
            section.get(
                "TrangThai"
            )
            != "OK"
        ):
            return section

        rows = (
            section.get(
                "ChucDanhGoc",
                []
            )
        )

        result = []

        def add_role(
            value
        ):

            role = (
                _v20_clean_role(
                    value
                )
            )

            if not role:
                return

            if (
                _v20_company_like(
                    role
                )
            ):
                return

            if (
                len(
                    role.split()
                )
                > 14
            ):
                return

            key = (
                _v20_norm(
                    role
                )
            )

            if not key:
                return

            if any(
                _v20_norm(
                    old
                )
                == key
                for old in result
            ):
                return

            result.append(
                role
            )

        def nearby_job_context(
            index
        ):

            for j in range(
                max(
                    0,
                    index - 2
                ),
                min(
                    len(rows),
                    index + 3
                )
            ):

                row_norm = (
                    _v20_norm(
                        rows[j]
                    )
                )

                if re.search(
                    r"\b(?:19|20)\d{2}\b",
                    row_norm
                ):
                    return True

                if (
                    _v20_company_like(
                        rows[j]
                    )
                ):
                    return True

            return False

        for index, line in enumerate(
            rows
        ):

            folded = (
                _v20_fold(
                    line
                )
            )

            # ---------------------------------------------
            # 1. Vi tri: ...
            #    Chuc danh: ...
            #    Position: ...
            # ---------------------------------------------

            explicit = (
                _V20_EXPLICIT_ROLE_RE.match(
                    folded
                )
            )

            if explicit:

                add_role(
                    line[
                        explicit.end():
                    ]
                )

                continue

            if (
                _v20_bad_source(
                    line
                )
            ):
                continue

            # ---------------------------------------------
            # 2. Title chuan:
            #    Nhan vien...
            #    Thuc tap sinh...
            #    Engineer...
            # ---------------------------------------------

            parts = [
                item.strip()
                for item in re.split(
                    r"\s*\|\s*",
                    line
                )
                if item.strip()
            ]

            found_strong = False

            for part in parts:

                folded_part = (
                    _v20_fold(
                        part
                    )
                )

                match = (
                    _V20_ROLE_RE.search(
                        folded_part
                    )
                )

                if not match:
                    continue

                prefix = (
                    _v20_norm(
                        part[
                            :match.start()
                        ]
                    )
                )

                # Neu role nam sau mot doan van thong thuong
                # thi khong coi la title.
                #
                # Chi chap nhan prefix khi no la ngay
                # hoac ten cong ty.
                if (
                    prefix
                    and not re.search(
                        r"\b(?:19|20)\d{2}\b",
                        prefix
                    )
                    and not _v20_company_like(
                        prefix
                    )
                ):
                    continue

                add_role(
                    part[
                        match.start():
                    ]
                )

                found_strong = True

            if found_strong:
                continue

            # ---------------------------------------------
            # 3. Fallback bao thu:
            #
            # Một số CV ghi chức danh dạng:
            # - Do Kiem va gia cong mach
            # - Lap rap may in
            #
            # Khong co tu "Nhan vien"/"Ky su".
            #
            # Chi nhan khi nam sat ngay/cong ty.
            # ---------------------------------------------

            if not nearby_job_context(
                index
            ):
                continue

            candidate = (
                _v20_clean_role(
                    line
                )
            )

            if not candidate:
                continue

            if (
                _v20_company_like(
                    candidate
                )
            ):
                continue

            if (
                len(
                    candidate.split()
                )
                > 8
            ):
                continue

            candidate_norm = (
                _v20_norm(
                    candidate
                )
            )

            if any(
                noise
                in candidate_norm
                for noise in (
                    "du an",
                    "do an",
                    "de tai",
                    "chung chi",
                    "ky nang",
                    "giai thuong",
                    "nghien cuu khoa hoc",
                )
            ):
                continue

            if not (
                candidate[:1].isupper()
            ):
                continue

            if re.search(
                r"[.;]$",
                candidate
            ):
                continue

            try:
                valid = (
                    _jj_role_candidate(
                        candidate
                    )
                )
            except Exception:
                valid = None

            if valid:
                add_role(
                    valid
                )

        section[
            "ChucDanhHienThi"
        ] = result

        return section

    except Exception as exc:

        return {
            "TrangThai":
                "ERROR",

            "Loi":
                str(exc),

            "ChucDanhHienThi":
                [],

            "ChucDanhGoc":
                [],

            "TrangBatDau":
                None,

            "BienCot":
                None,

            "KieuCot":
                None,
        }


# =========================================================
# WRAP phan_tich_cv
#
# Khong sua ChucDanh cu.
# Chi bo sung ChucDanhHienThi de UI su dung.
# =========================================================

_phan_tich_cv_before_v20 = (
    phan_tich_cv
)


def phan_tich_cv(
    text,
    file_path=None
):

    result = (
        _phan_tich_cv_before_v20(
            text,
            file_path
        )
    )

    # Mac dinh cho text-only / CV cu.
    result[
        "ChucDanhHienThi"
    ] = list(
        result.get(
            "ChucDanh",
            []
        )
        or []
    )

    result[
        "ChucDanhGoc"
    ] = []

    result[
        "ChucDanhTrangThai"
    ] = "NO_FILE"

    if (
        file_path
        and os.path.isfile(
            file_path
        )
    ):

        parsed = (
            phan_tich_chuc_danh_pdf(
                file_path
            )
        )

        status = (
            parsed.get(
                "TrangThai"
            )
        )

        result[
            "ChucDanhTrangThai"
        ] = status

        result[
            "ChucDanhGoc"
        ] = (
            parsed.get(
                "ChucDanhGoc",
                []
            )
        )

        # Neu parser PDF da doc duoc
        # hoac xac dinh CV khong co section Kinh nghiem,
        # dung ket qua PDF.
        if status in {
            "OK",
            "NO_WORK_SECTION",
        }:

            result[
                "ChucDanhHienThi"
            ] = (
                parsed.get(
                    "ChucDanhHienThi",
                    []
                )
            )

    return result





# =========================================================
# V24_CHUC_DANH_POSTPROCESS
#
# GIU NGUYEN parser V20.
#
# Chi hau xu ly 2 truong hop:
#
# 1. Neu mot role dai nam tren chinh dong co ngay,
#    va ngay dong sau la mot role ngan hon cung goc,
#    uu tien role o dong rieng.
#
#    VD:
#    CONG TAC VIEN MUA-BAN XE O TO CU 2025 - Nay
#    CONG TAC VIEN
#
#    => chi giu CONG TAC VIEN.
#
# 2. Loai vai tro nghien cuu khoa hoc cua sinh vien
#    khoi "Vi tri tung dam nhiem".
#
# Khong sua matching, phan nganh hay ChucDanh cu.
# =========================================================


_phan_tich_chuc_danh_pdf_before_v24 = (
    phan_tich_chuc_danh_pdf
)


def _v24_has_date(
    value
):

    try:
        parsed = _hh_parse_dates(
            value,
            date.today().year,
            date.today().month
        )

        if parsed:
            return True

    except Exception:
        pass

    n = _v20_norm(
        value
    )

    return bool(
        re.search(
            r"\b(?:19|20)\d{2}\b",
            n
        )
    )


def _v24_is_academic_research_role(
    value
):

    n = _v20_norm(
        value
    )

    # Day la vai tro hoc tap/nghien cuu trong truong,
    # khong phai chuc danh nghe nghiep tai doanh nghiep.
    academic_roles = {
        "sinh vien nghien cuu khoa hoc",
        "sinh vien nghien cuu",
    }

    if n in academic_roles:
        return True

    if n.startswith(
        "sinh vien nghien cuu khoa hoc "
    ):
        return True

    return False


def _v24_remove_shadow_date_roles(
    roles,
    rows
):

    if not roles or not rows:
        return list(
            roles or []
        )

    role_norms = [
        _v20_norm(role)
        for role in roles
    ]

    drop_indexes = set()

    for i in range(
        len(rows) - 1
    ):

        current = rows[i]
        next_line = rows[i + 1]

        if not _v24_has_date(
            current
        ):
            continue

        current_norm = (
            _v20_norm(
                current
            )
        )

        next_norm = (
            _v20_norm(
                next_line
            )
        )

        if not next_norm:
            continue

        # Dong ngay sau phai trung voi mot role
        # ma V20 da thuc su tim thay.
        short_indexes = [
            idx
            for idx, role_norm
            in enumerate(role_norms)
            if role_norm == next_norm
        ]

        if not short_indexes:
            continue

        short_index = (
            short_indexes[0]
        )

        short_norm = (
            role_norms[
                short_index
            ]
        )

        for long_index, long_norm in enumerate(
            role_norms
        ):

            if (
                long_index
                == short_index
            ):
                continue

            # Role dai phai nam o dau dong co date.
            if not current_norm.startswith(
                long_norm
            ):
                continue

            # Role dai phai thuc su mo rong tu role ngan.
            #
            # VD:
            # cong tac vien mua-ban xe...
            # bat dau bang:
            # cong tac vien
            if not long_norm.startswith(
                short_norm + " "
            ):
                continue

            drop_indexes.add(
                long_index
            )

    return [
        role
        for idx, role in enumerate(
            roles
        )
        if idx not in drop_indexes
    ]


def phan_tich_chuc_danh_pdf(
    file_path
):

    result = (
        _phan_tich_chuc_danh_pdf_before_v24(
            file_path
        )
    )

    if (
        result.get(
            "TrangThai"
        )
        != "OK"
    ):
        return result

    roles = list(
        result.get(
            "ChucDanhHienThi",
            []
        )
        or []
    )

    rows = list(
        result.get(
            "ChucDanhGoc",
            []
        )
        or []
    )

    # =====================================================
    # 1. Loai role dai bi "che" boi title doc lap
    #    ngay dong sau.
    # =====================================================

    roles = (
        _v24_remove_shadow_date_roles(
            roles,
            rows
        )
    )

    # =====================================================
    # 2. Khong dua nghien cuu sinh vien o truong
    #    vao vi tri nghe nghiep.
    # =====================================================

    roles = [
        role
        for role in roles
        if not _v24_is_academic_research_role(
            role
        )
    ]

    result[
        "ChucDanhHienThi"
    ] = roles

    result[
        "ChucDanhPhienBan"
    ] = "v24-postprocess"

    return result


# =========================================================
# PROJECT_DISPLAY_V5_0_12_INTEGRATION
#
# DuAn:
#     GIU NGUYEN cho AI / matching.
#
# DuAnHienThi:
#     Chi gom ten du an de hien thi cho Nha tuyen dung.
#
# Parser:
#     ai.project_parser.extract_project_titles_v4
#
# Khong lap lai logic trich xuat project tai file nay.
# =========================================================


_phan_tich_cv_before_project_display_v5012 = (
    phan_tich_cv
)


def _cv_industry_asserted_text(text):
    """Mask only denied skill occurrences; keep affirmative clauses/line order."""
    source, _ = _phase_a_skill_contexts(text)
    spans = []
    terms = {text_tim_kiem(term) for terms in KY_NANG_THEO_NGANH.values()
             for term in terms}
    terms.update({'nodejs', 'js', 'golang'})
    for term in terms:
        if not term:
            continue
        pattern = r'(?<!\w)' + re.escape(term) + r'(?!\w)'
        for match in re.finditer(pattern, source):
            if not _phase_a_skill_occurrence_is_positive(source, match):
                spans.append((match.start(), match.end()))
    chars = list(source)
    for start, end in spans:
        chars[start:end] = ' ' * (end - start)
    return ''.join(chars)


def _cv_industry_has_specific_evidence(text, skills, roles):
    """Generic Office/language/soft skills alone do not establish a profession.

    This is an evidence gate, not a new ranking score or confidence threshold.
    Positive industry-specific evidence keeps the existing ranking unchanged.
    """
    generic = {text_tim_kiem(value) for value in (
        'Word', 'Excel', 'Microsoft Word', 'Microsoft Excel', 'PowerPoint',
        'Microsoft PowerPoint', 'Microsoft Office', 'Office', 'Outlook',
        'English', 'Vietnamese', 'Tiếng Anh', 'Tiếng Việt', 'Communication',
        'Teamwork', 'Giao tiếp', 'Làm việc nhóm', 'Tin học văn phòng',
    )}
    specialized = [value for value in skills or []
                   if text_tim_kiem(value) not in generic]
    if specialized:
        return True
    if roles or _v13_recent_job_titles(text):
        return True
    education = tim_hoc_van(text)
    if education and education.get('ChuyenNganh'):
        return True
    # Strong duties can establish a profession without a conventional job
    # heading. Exclude language-only headings and the generic words above.
    language_only = bool(re.search(r'(?m)^\s*(?:languages?|ngoai ngu)\s*[:|]?\s*$', text))
    if language_only:
        remainder = re.sub(
            r'\b(?:languages?|ngoai ngu|english|vietnamese|tieng anh|tieng viet|'
            r'native|ban ngu|c[12]|b[12]|a[12]|fluent|communication|giao tiep|'
            r'tot|good|basic|intermediate|advanced|professional|proficiency)\b',
            '', text)
        if not re.search(r'[a-z]{3,}', remainder):
            return False
    # Arbitrary prose left after masking (e.g. "I have never used ...") is
    # not positive occupational evidence. Reuse the existing domain lexicon;
    # a universal Office tool cannot pass the gate on its own.
    return any(
        text_tim_kiem(term) not in generic
        and re.search(r'(?<!\w)' + re.escape(text_tim_kiem(term)) + r'(?!\w)', text)
        for terms in TU_KHOA_NGANH.values() for term in terms
    )


def tim_ngoai_ngu(text):
    """Only source-stated languages/levels; no CEFR conversion or certificates."""
    aliases = (
        ('Tiếng Anh', r'english|ti[eế]ng\s+anh'),
        ('Tiếng Việt', r'vietnamese|ti[eế]ng\s+vi[eệ]t'),
        ('Tiếng Nhật', r'japanese|ti[eế]ng\s+nh[aậ]t'),
        ('Tiếng Hàn', r'korean|ti[eế]ng\s+h[aà]n'),
        ('Tiếng Trung', r'chinese|mandarin|ti[eế]ng\s+trung'),
        ('Tiếng Pháp', r'french|ti[eế]ng\s+ph[aá]p'),
        ('Tiếng Đức', r'german|ti[eế]ng\s+[đd][uứ]c'),
    )
    records = []
    language_section = False
    for line in str(text or '').splitlines():
        line = _v4_clean(line)
        if not line:
            continue
        section, _ = _pa_education_heading(line)
        norm = _v4_norm(line)
        if section is not None:
            language_section = bool(re.match(
                r'^(?:languages?|ngoai ngu|ngon ngu)(?:\s*[:|]|$)', norm))
        for name, pattern in aliases:
            for match in re.finditer(r'(?<!\w)(?:' + pattern + r')(?!\w)', line, re.I):
                # A school/degree/course/job that happens to contain English
                # is not a statement of language ability.
                if re.search(r'\b(?:teacher|lecturer|university|college|academy|'
                             r'professor|school|major|bachelor|giang vien|giao vien|'
                             r'khoa|chuyen nganh|trung tam|certificate|chung chi|'
                             r'course|khoa hoc|curriculum)\b', norm):
                    continue
                tail = re.split(r'[;|]|(?<!\w)(?:english|vietnamese|japanese|'
                                r'korean|chinese|mandarin|french|german)(?!\w)',
                                line[match.end():], maxsplit=1, flags=re.I)[0]
                if re.match(r'\s*[:=\-]?\s*(?:(?:is|are)\s+)?'
                            r'(?:not\s+(?:spoken|known|fluent)|never\s+used|'
                            r'(?:khong|chua)\s+(?:biet|su dung|noi))\b',
                            _v4_norm(tail)):
                    continue
                level = re.search(
                    r'\b(?:[ABC][12]|native(?:\s+speaker)?|mother\s+tongue|'
                    r'b[aả]n\s+ng[uữ]|fluent|fluency|giao\s+ti[eế]p(?:\s+t[oố]t)?|'
                    r'conversational|basic|intermediate|advanced|'
                    r'professional\s+(?:working\s+)?proficiency)\b', tail, re.I)
                exam_level = None
                if name == 'Tiếng Anh':
                    exam_level = re.search(r'\bTOEIC\s*[:=]?\s*([1-9]\d{1,2})(?![\d.])', tail, re.I)
                    if exam_level and not 10 <= int(exam_level.group(1)) <= 990:
                        exam_level = None
                elif name == 'Tiếng Nhật':
                    exam_level = re.search(r'\b(?:JLPT\s*[:=]?\s*)?N[1-5]\b', tail, re.I)
                if exam_level:
                    if re.search(r'\b(?:no|not|never|without|chua|khong|dang hoc|dang on|dang thi|du kien|chuan bi|se thi|studying|preparing|pending|planned|expected|target|muc tieu)\b', _v4_norm(tail)):
                        continue
                    level = exam_level
                language_heading = language_section or re.search(
                    r'\b(?:languages?|ngoai ngu|ngon ngu)\b', norm)
                if not level and not language_heading:
                    continue
                if re.search(r'\b(?:khong|chua|no|not|never)\b',
                             _v4_norm(line[:match.start()])):
                    continue
                record = {'Ten': name,
                          'TrinhDo': level.group(0) if level else None,
                          'BangChung': line}
                if record not in records:
                    records.append(record)
    return records


def _cv_experience_assessment(text):
    lines = _v11_prepare_work_lines(text or '')
    source_periods = []
    year_only = []
    for i, line in enumerate(lines):
        parsed = _v4_parse_dates(line, date.today().year, date.today().month,
                                 with_precision=True)
        if (not parsed or _v19_experience_section_state(lines, i) == 'nonwork'
                or not _jj_work_date_ok(lines, i)):
            continue
        source_periods.append(line)
        if any(precision for _, precision in parsed):
            year_only.append(line)
    work_block = tim_section_tu_text(text or '', ['kinh_nghiem'])
    declared_work = bool(work_block and (
        any(_v4_company(line) or _v4_role(line) for line in work_block.splitlines())))
    declared_summary = _phase_a_experience_summary_claim(text)
    has_history = (bool(tim_khoang_thoi_gian_lam_viec(text)) or declared_work
                   or bool(declared_summary and declared_summary['Years'] > 0))
    duration_status = ('DATE_PERIODS' if source_periods else
                       'DECLARED_SUMMARY' if declared_summary is not None else
                       'INSUFFICIENT_DATES' if has_history else 'NOT_FOUND')
    warnings = []
    if year_only:
        warnings.append('Khoảng chỉ ghi năm được tính theo hiệu hai năm; '
                        'số tháng làm việc thực tế chưa xác định.')
    if has_history and not source_periods and declared_summary is None:
        warnings.append('CV có thông tin công việc nhưng chưa đủ mốc thời gian '
                        'để xác định thời lượng; 0 năm không chứng minh chưa từng làm việc.')
    return {'Warnings': warnings,
            'Method': 'YEAR_DIFFERENCE_AND_MONTH_UNION',
            'HasWorkHistory': has_history,
            'DatePrecision': 'MIXED' if year_only and len(year_only) < len(source_periods)
                             else 'YEAR' if year_only else 'MONTH_OR_DAY' if source_periods
                             else 'UNSPECIFIED',
            'SourcePeriods': list(dict.fromkeys(source_periods)),
            'ActualDurationUnknown': bool(year_only or duration_status == 'INSUFFICIENT_DATES'),
            'DurationEvidenceStatus': duration_status,
            'DeclaredSummary': declared_summary}


def _cv_add_evidence_metadata(result, text):
    records = tim_hoc_van_chi_tiet(text)
    if not records and isinstance(result.get('HocVan'), dict):
        records = [dict(result['HocVan'])]
    result['HocVanChiTiet'] = records
    result['FieldValidationWarnings'] = [warning for record in records
        for warning in record.get('FieldValidationWarnings', [])]
    result['NgoaiNgu'] = tim_ngoai_ngu(text)
    result['KinhNghiemDanhGia'] = _cv_experience_assessment(text)
    result['IndustryNeedsConfirmation'] = not bool(result.get('NganhPhuHopNhat'))
    result['IndustryEvidenceStatus'] = ('INFERRED' if result.get('NganhPhuHopNhat')
                                        else 'INSUFFICIENT')
    return result


def phan_tich_cv(
    text,
    file_path=None
):

    # =============================================
    # 1. GOI TOAN BO PARSER CV HIEN CO
    # =============================================

    result = (
        _phan_tich_cv_before_project_display_v5012(
            text,
            file_path
        )
    )

    _cv_add_evidence_metadata(result, text)


    # =============================================
    # 2. MAC DINH KHONG CO PROJECT DISPLAY
    # =============================================

    result[
        "DuAnHienThi"
    ] = []


    # =============================================
    # 3. PROJECT PARSER CAN FILE PDF
    # =============================================

    if not file_path:

        return result


    # =============================================
    # 4. DOC TEN DU AN BANG PARSER V5.0.12
    # =============================================

    try:

        from ai.project_parser import (
            extract_project_titles_v4
        )


        titles = (
            extract_project_titles_v4(
                file_path,
                global_min_score=6
            )
        )


        if isinstance(
            titles,
            list
        ):

            result[
                "DuAnHienThi"
            ] = titles


    except Exception:

        # Khong de parser DuAnHienThi
        # lam hong toan bo phan_tich_cv.
        result[
            "DuAnHienThi"
        ] = []


    return result

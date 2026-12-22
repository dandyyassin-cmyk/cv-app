import json
import re
import smtplib
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests
import streamlit as st
from google import genai
from pypdf import PdfReader

# إعدادات الصفحة
st.set_page_config(
    page_title="مساعد البحث عن الوظائف بالذكاء الاصطناعي",
    page_icon="💼",
    layout="wide",
)

# تنسيق بسيط للواجهة
st.markdown(
    """
    <style>
    .block-container { padding-top: 2rem; }
    .job-card {
        padding: 1rem;
        border-radius: 10px;
        border: 1px solid #ddd;
        margin-bottom: 1rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("💼 تطبيق البحث والتقديم على الوظائف بالـ CV فقط")
st.caption("ارفع سيرتك الذاتية، خلي الذكاء الاصطناعي يلقى لك الوظائف المناسبة، ورسل طلبك مباشرة من هنا.")

# حفظ الحالة بين الخطوات
if "cv_text" not in st.session_state:
    st.session_state.cv_text = ""
if "cv_bytes" not in st.session_state:
    st.session_state.cv_bytes = None
if "cv_analysis" not in st.session_state:
    st.session_state.cv_analysis = None
if "jobs" not in st.session_state:
    st.session_state.jobs = []
if "selected_job" not in st.session_state:
    st.session_state.selected_job = None
if "cover_letter" not in st.session_state:
    st.session_state.cover_letter = ""
if "email_subject" not in st.session_state:
    st.session_state.email_subject = ""

# القائمة الجانبية للإعدادات والمفاتيح
with st.sidebar:
    st.header("⚙️ الإعدادات والمفاتيح")
    gemini_key = st.text_input("🔑 Gemini API Key", type="password", help="كتجيبو مجاناً من Google AI Studio")
    gemini_model = st.selectbox(
        "🤖 نموذج الذكاء الاصطناعي",
        ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"],
        index=0,
    )
    rapidapi_key = st.text_input(
        "🔍 RapidAPI Key (JSearch)",
        type="password",
        help="كتجيبو من rapidapi.com (خطة مجانية 200 بحث فالشهر)",
    )
    demo_mode = st.checkbox("🧪 تفعيل وضع التجربة (بلا RapidAPI)", value=False)

    st.divider()
    st.subheader("📧 إعدادات الإرسال (Gmail)")
    sender_email = st.text_input("إيميلك (Gmail)", placeholder="example@gmail.com")
    gmail_app_password = st.text_input(
        "كلمة مرور التطبيق (App Password)",
        type="password",
        help="ماشي كود Gmail العادي! خاصك تصاوب App Password من إعدادات الأمان في Google.",
    )


def extract_pdf_text(uploaded_file) -> str:
    reader = PdfReader(uploaded_file)
    text_parts = []
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text_parts.append(page_text)
    return "\n".join(text_parts).strip()


def clean_json_response(raw_text: str) -> dict:
    cleaned = re.sub(r"```json\s*|\s*```", "", raw_text).strip()
    return json.loads(cleaned)


def analyze_cv_with_ai(cv_text: str, api_key: str, model_name: str) -> dict:
    client = genai.Client(api_key=api_key)
    prompt = f"""
    حلل السيرة الذاتية التالية واستخرج المعلومات بصيغة JSON فقط بدون أي نص إضافي خارج JSON:
    {{
        "job_titles": ["أفضل 3 مسميات وظيفية مناسبة باللغة الإنجليزية للبحث العالمي"],
        "skills": ["أهم 8 مهارات"],
        "experience_years": "سنوات الخبرة التقديرية",
        "summary_ar": "ملخص احترافي قصير لملف المترشح باللغة العربية"
    }}

    السيرة الذاتية:
    {cv_text[:8000]}
    """
    response = client.models.generate_content(model=model_name, contents=prompt)
    return clean_json_response(response.text)


def search_jobs_jsearch(query: str, api_key: str) -> list:
    url = "https://jsearch.p.rapidapi.com/search"
    headers = {
        "X-RapidAPI-Key": api_key,
        "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
    }
    params = {"query": query, "page": "1", "num_pages": "1"}
    resp = requests.get(url, headers=headers, params=params, timeout=20)
    resp.raise_for_status()
    return resp.json().get("data", [])


def get_demo_jobs(query: str) -> list:
    return [
        {
            "job_title": f"{query} (وظيفة تجريبية)",
            "employer_name": "Tech Maroc Solutions",
            "job_city": "Casablanca",
            "job_country": "MA",
            "job_description": (
                "نبحث عن مرشح متحمس للانضمام إلى فريقنا في الدار البيضاء. "
                "المهام تشمل تطوير الحلول والعمل ضمن فريق تقني. "
                "للتقديم يرجى إرسال سيرتك الذاتية إلى: hr@example-company.com"
            ),
            "job_apply_link": "https://www.linkedin.com/jobs",
        },
        {
            "job_title": f"Junior {query} - Remote",
            "employer_name": "Global Remote Corp",
            "job_city": "Remote",
            "job_country": "Global",
            "job_description": (
                "فرصة عمل عن بعد بدوام كامل. المطلوب مهارات جيدة في التواصل وحل المشكلات. "
                "أرسل ملفك إلى: jobs@remote-demo.org"
            ),
            "job_apply_link": "https://www.indeed.com",
        },
    ]


def generate_cover_letter(cv_text: str, job: dict, language: str, api_key: str, model_name: str) -> tuple[str, str]:
    client = genai.Client(api_key=api_key)
    prompt = f"""
    اكتب رسالة تقديم (Cover Letter) احترافية ومقنعة ومختصرة مخصصة لهذه الوظيفة بناءً على السيرة الذاتية.
    لغة الرسالة المطلوبة: {language}

    أرجع النتيجة بصيغة JSON فقط بهذا الشكل:
    {{
        "subject": "عنوان بريد إلكتروني احترافي مناسب للتقديم",
        "body": "نص رسالة التقديم كاملة"
    }}

    معلومات الوظيفة:
    - المسمى: {job.get('job_title')}
    - الشركة: {job.get('employer_name')}
    - الوصف: {str(job.get('job_description', ''))[:3000]}

    السيرة الذاتية للمترشح:
    {cv_text[:5000]}
    """
    response = client.models.generate_content(model=model_name, contents=prompt)
    data = clean_json_response(response.text)
    return data.get("subject", ""), data.get("body", "")


def send_application_email(
    sender: str,
    app_password: str,
    receiver: str,
    subject: str,
    body: str,
    cv_pdf_bytes: bytes,
):
    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = receiver
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    attachment = MIMEApplication(cv_pdf_bytes, _subtype="pdf")
    attachment.add_header("Content-Disposition", "attachment", filename="CV.pdf")
    msg.attach(attachment)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(sender, app_password)
        server.send_message(msg)


# ================= الخطوة 1: رفع وتحليل السيرة الذاتية =================
st.header("1️⃣ ارفع سيرتك الذاتية (PDF)")
uploaded_cv = st.file_uploader("اختر ملف السيرة الذاتية بصيغة PDF", type=["pdf"])

if uploaded_cv is not None:
    st.session_state.cv_bytes = uploaded_cv.getvalue()
    st.session_state.cv_text = extract_pdf_text(uploaded_cv)

    if not st.session_state.cv_text:
        st.error("ما قدرناش نقراو النص من هاد الـ PDF. تأكد أن الملف ماشي مجرد صورة مسكانية.")
    else:
        st.success("✅ تم استخراج نص السيرة الذاتية بنجاح!")
        if st.button("🧠 تحليل السيرة الذاتية واقتراح وظائف"):
            if not gemini_key:
                st.warning("عافاك دخل Gemini API Key في القائمة الجانبية أولاً.")
            else:
                with st.spinner("جاري تحليل سيرتك الذاتية..."):
                    try:
                        st.session_state.cv_analysis = analyze_cv_with_ai(
                            st.session_state.cv_text, gemini_key, gemini_model
                        )
                    except Exception as e:
                        st.error(f"وقع خطأ أثناء التحليل: {e}")

if st.session_state.cv_analysis:
    analysis = st.session_state.cv_analysis
    col1, col2 = st.columns(2)
    with col1:
        st.info(f"**ملخص ملفك:**\n\n{analysis.get('summary_ar', '')}")
        st.write(f"**سنوات الخبرة التقديرية:** {analysis.get('experience_years', '-')}")
    with col2:
        st.write("**أهم المهارات:**", " ، ".join(analysis.get("skills", [])))
        st.write("**الوظائف المقترحة:**", " ، ".join(analysis.get("job_titles", [])))


# ================= الخطوة 2: البحث عن الوظائف =================
if st.session_state.cv_text:
    st.divider()
    st.header("2️⃣ البحث عن الوظائف المناسبة")

    suggested_titles = (
        st.session_state.cv_analysis.get("job_titles", ["Software Developer"])
        if st.session_state.cv_analysis
        else ["Software Developer"]
    )

    c1, c2 = st.columns([2, 1])
    with c1:
        chosen_role = st.selectbox("اختر المسمى الوظيفي (أو عدّل عليه أسفله):", suggested_titles)
        custom_role = st.text_input("أو اكتب مسمى وظيفي آخر للبحث:", value=chosen_role)
    with c2:
        location = st.text_input("الدولة / المدينة (أو Remote):", value="Morocco")

    if st.button("🔎 ابحث عن الوظائف الآن"):
        query = f"{custom_role} in {location}".strip()
        if demo_mode:
            st.session_state.jobs = get_demo_jobs(custom_role)
            st.info("تم عرض وظائف تجريبية للتجربة.")
        elif not rapidapi_key:
            st.warning("دخل RapidAPI Key فالقائمة الجانبية، أو فعّل 'وضع التجربة' باش تشوف كيفاش خدام التطبيق.")
        else:
            with st.spinner("جاري البحث عن عروض العمل..."):
                try:
                    st.session_state.jobs = search_jobs_jsearch(query, rapidapi_key)
                    if not st.session_state.jobs:
                        st.warning("ما لقيناش وظائف بهاد العنوان، جرب تبدل الكلمة المفتاحية أو المكان.")
                except Exception as e:
                    st.error(f"وقع مشكل في البحث: {e}")


# ================= الخطوة 3: عرض الوظائف والتقديم من داخل التطبيق =================
if st.session_state.jobs:
    st.divider()
    st.header(f"3️⃣ الوظائف المتاحة ({len(st.session_state.jobs)})")

    for idx, job in enumerate(st.session_state.jobs[:10]):
        title = job.get("job_title", "بدون عنوان")
        company = job.get("employer_name", "شركة غير محددة")
        city = job.get("job_city") or ""
        country = job.get("job_country") or ""
        desc = job.get("job_description", "")

        with st.expander(f"📌 {title} — {company} ({city} {country})"):
            st.write(desc[:800] + ("..." if len(desc) > 800 else ""))
            col_a, col_b = st.columns(2)
            with col_a:
                if st.button("✍️ تحضير رسالة التقديم والإرسال من هنا", key=f"select_{idx}"):
                    st.session_state.selected_job = job
                    st.session_state.cover_letter = ""
                    st.session_state.email_subject = ""
            with col_b:
                apply_link = job.get("job_apply_link")
                if apply_link:
                    st.link_button("🌐 رابط العرض الأصلي", apply_link)


# ================= نافذة التقديم وإرسال البريد =================
if st.session_state.selected_job:
    job = st.session_state.selected_job
    st.divider()
    st.header(f"📩 التقديم على: {job.get('job_title')} — {job.get('employer_name')}")

    # محاولة استخراج الإيميل أوتوماتيكياً من وصف الوظيفة إذا كان موجوداً
    found_emails = re.findall(
        r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
        str(job.get("job_description", "")),
    )
    default_hr_email = found_emails[0] if found_emails else ""

    lang = st.selectbox("لغة رسالة التقديم:", ["العربية", "Français", "English"])

    if st.button("✨ اكتب رسالة التقديم بالذكاء الاصطناعي"):
        if not gemini_key:
            st.warning("دخل Gemini API Key في القائمة الجانبية أولاً.")
        else:
            with st.spinner("جاري كتابة رسالة تقديم احترافية..."):
                try:
                    subj, body = generate_cover_letter(
                        st.session_state.cv_text, job, lang, gemini_key, gemini_model
                    )
                    st.session_state.email_subject = subj
                    st.session_state.cover_letter = body
                except Exception as e:
                    st.error(f"خطأ في توليد الرسالة: {e}")

    hr_email = st.text_input(
        "📧 إيميل الشركة / المشغل (HR Email):",
        value=default_hr_email,
        placeholder="hr@company.com",
        help="إذا كان الإيميل مذكور في الإعلان كيتعمر أوتوماتيكياً، وإلا دخلو هنا.",
    )
    subject_input = st.text_input("عنوان الرسالة (Subject):", value=st.session_state.email_subject)
    body_input = st.text_area("نص رسالة التقديم:", value=st.session_state.cover_letter, height=250)

    if st.button("🚀 إرسال الـ CV ورسالة التقديم الآن", type="primary"):
        if not sender_email or not gmail_app_password:
            st.warning("عمر إيميلك و App Password ديال Gmail في القائمة الجانبية.")
        elif not hr_email:
            st.warning("خاصك تدخل إيميل الشركة المستلمة للطلب.")
        elif not body_input:
            st.warning("اكتب أو ولّد رسالة التقديم أولاً.")
        elif not st.session_state.cv_bytes:
            st.warning("تأكد أنك رافع ملف الـ CV.")
        else:
            with st.spinner("جاري إرسال ملفك..."):
                try:
                    send_application_email(
                        sender=sender_email,
                        app_password=gmail_app_password,
                        receiver=hr_email,
                        subject=subject_input or f"Application for {job.get('job_title')}",
                        body=body_input,
                        cv_pdf_bytes=st.session_state.cv_bytes,
                    )
                    st.success(f"🎉 تم إرسال سيرتك الذاتية ورسالة التقديم بنجاح إلى {hr_email}!")
                except Exception as e:
                    st.error(f"تعذر الإرسال. تأكد من App Password ديال Gmail. التفاصيل: {e}")

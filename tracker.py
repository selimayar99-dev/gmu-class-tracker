import time
import requests

# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------
DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/1540197330630737970/mVRn351HDzlOJszsl7j_xLYhCk6ICjUbnnaiRMqJtCSbtONol9haC8uxfvA9P0zn2VFl"
TERM = "202670"         # Fall 2026 Term Code

# Categorized list of all 71 target CRNs
COURSES = {
    "MATH 203 (Linear Algebra)": [
        "74965"
    ],
    "ECE 201 (Signals & Systems Lab)": [
        "76110"
    ],
    "COMM 101": [
        "71159", "71160", "71161", "71162", "71163", 
        "71164", "71165", "71166", "71167", "71168"
    ],
    "ENGH 302": [
        "75425", "75426", "75427", "75428", "75429", "75430", "75431", "75432", 
        "75433", "75434", "75435", "75436", "75437", "75438", "75439", "75440", 
        "75441", "75445", "75446", "80091", "80092", "80093", "75448", "75449", 
        "75450", "75451", "75452", "75453", "75455", "75456", "75457", "75458", 
        "75459", "75460", "75461", "75462", "75465", "75466", "75476", "75477", 
        "75478", "75479", "75480", "75481", "75482", "75483", "75484", "75485", 
        "75486", "75487", "75488", "75489", "75490", "75491", "75496", "75497", 
        "75498", "75499"
    ]
}

SEARCH_URL = "https://patriotweb.gmu.edu/pls/prod/bwckschd.p_disp_detail_sched"

def send_alert(course_name, crn):
    message = {
        "content": f"🚨 **SPOT OPEN!**\nCourse: **{course_name}**\nCRN: **{crn}**\n[Register on Patriot Web Immediately](https://patriotweb.gmu.edu/)"
    }
    try:
        requests.post(DISCORD_WEBHOOK_URL, json=message)
    except Exception as e:
        print(f"Failed to send Discord alert: {e}")

def check_crn(crn):
    params = {"term_in": TERM, "crn_in": crn}
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    
    try:
        res = requests.get(SEARCH_URL, params=params, headers=headers, timeout=10)
        if "Seats" in res.text:
            lines = res.text.split("\n")
            for i, line in enumerate(lines):
                if "Seats" in line and i + 3 < len(lines):
                    if "class=\"dddefault\"" in lines[i+3] and ">0<" not in lines[i+3]:
                        return True
    except Exception as e:
        print(f"Error checking CRN {crn}: {e}")
    return False

def run_sweep():
    total_crns = sum(len(crns) for crns in COURSES.values())
    print(f"Starting sweep across {total_crns} sections...")
    
    for course_name, crn_list in COURSES.items():
        for crn in crn_list:
            if check_crn(crn):
                print(f"✨ Spot found for {course_name} (CRN {crn})!")
                send_alert(course_name, crn)
            time.sleep(0.5)

if __name__ == "__main__":
    run_sweep()

if __name__ == "__main__":
    # TEMPORARY TEST ALERT
    send_alert("TEST COURSE 101", "99999")
    
    run_sweep()

from fastapi import FastAPI
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import math
import os

app = FastAPI()

# Allow CORS for local testing
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Payroll Configuration ---
# برای سال ۱۴۰۶ می‌توانید این مقادیر را تغییر دهید
PAYROLL_CONFIG = {
    "tax": {
        "exemption_limit": 40_000_000, # سقف معافیت ماهانه (تومان)
        "brackets": [
            {"up_to": 80_000_000, "rate": 0.10},
            {"up_to": 100_000_000, "rate": 0.15},
            {"up_to": 120_000_000, "rate": 0.20},
            {"up_to": 140_000_000, "rate": 0.25},
            {"up_to": float('inf'), "rate": 0.30}
        ]
    },
    "insurance": {
        "normal": {"employee": 0.07, "employer": 0.23},
        "custom": {"employee": 0.00, "employer": 0.30}
    },
    "bonus": {
        # سقف عیدی ماهانه (تومان) - قابل تنظیم
        "monthly_ceiling": 3_000_000 
    }
}

class CalculationRequest(BaseModel):
    netAmount: float
    scenario: str
    currency: str

def calculate_tax(gross: float) -> float:
    """محاسبه مالیات پلکانی بر اساس حقوق ناخالص"""
    if gross <= PAYROLL_CONFIG["tax"]["exemption_limit"]:
        return 0.0
    
    tax = 0.0
    remaining = gross - PAYROLL_CONFIG["tax"]["exemption_limit"]
    previous_limit = PAYROLL_CONFIG["tax"]["exemption_limit"]

    for bracket in PAYROLL_CONFIG["tax"]["brackets"]:
        bracket_size = bracket["up_to"] - previous_limit
        if remaining > bracket_size:
            tax += bracket_size * bracket["rate"]
            remaining -= bracket_size
            previous_limit = bracket["up_to"]
        else:
            tax += remaining * bracket["rate"]
            break
            
    return tax

def calculate_gross_from_net_normal(target_net: float) -> float:
    """تبدیل خالص به ناخالص با استفاده از روش جستجوی دودویی (Binary Search)"""
    low = target_net
    high = target_net * 5 # Safe upper bound
    mid = 0.0
    
    for _ in range(100): # 100 iterations is more than enough for high precision
        mid = (low + high) / 2
        tax = calculate_tax(mid)
        employee_insurance = mid * PAYROLL_CONFIG["insurance"]["normal"]["employee"]
        current_net = mid - tax - employee_insurance
        
        if abs(current_net - target_net) < 0.5:
            break
            
        if current_net < target_net:
            low = mid
        else:
            high = mid
            
    return round(mid)

@app.post("/api/calculate")
def calculate_payroll(request: CalculationRequest):
    # Convert to Toman for internal calculation if input is Rial
    target_net_toman = request.netAmount / 10 if request.currency == 'rial' else request.netAmount
    
    gross_toman = 0
    employee_insurance_toman = 0
    employer_insurance_toman = 0
    tax_toman = 0
    final_net_toman = 0

    if request.scenario == 'normal':
        gross_toman = calculate_gross_from_net_normal(target_net_toman)
        tax_toman = calculate_tax(gross_toman)
        employee_insurance_toman = gross_toman * PAYROLL_CONFIG["insurance"]["normal"]["employee"]
        employer_insurance_toman = gross_toman * PAYROLL_CONFIG["insurance"]["normal"]["employer"]
        final_net_toman = gross_toman - tax_toman - employee_insurance_toman
    elif request.scenario == 'custom':
        # در حالت custom: gross*(1 - 0.30) = net => gross = net / 0.70
        employer_rate = PAYROLL_CONFIG["insurance"]["custom"]["employer"]
        gross_toman = round(target_net_toman / (1 - employer_rate))
        tax_toman = calculate_tax(gross_toman)
        employee_insurance_toman = 0
        employer_insurance_toman = gross_toman * employer_rate
        final_net_toman = target_net_toman

    severance_toman = gross_toman / 12
    bonus_toman = min((gross_toman * 2) / 12, PAYROLL_CONFIG["bonus"]["monthly_ceiling"])
    
    if request.scenario == 'normal':
        total_employer_cost_toman = gross_toman + employer_insurance_toman + severance_toman + bonus_toman
    else:
        total_employer_cost_toman = final_net_toman + employer_insurance_toman + tax_toman + severance_toman + bonus_toman

    # Convert back to requested currency
    multiplier = 10 if request.currency == 'rial' else 1
    
    return {
        "gross": round(gross_toman * multiplier),
        "employeeInsurance": round(employee_insurance_toman * multiplier),
        "employerInsurance": round(employer_insurance_toman * multiplier),
        "tax": round(tax_toman * multiplier),
        "net": round(final_net_toman * multiplier),
        "totalEmployerCost": round(total_employer_cost_toman * multiplier),
        "severance": round(severance_toman * multiplier),
        "bonus": round(bonus_toman * multiplier),
    }

# Serve static files
app.mount("/", StaticFiles(directory="static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

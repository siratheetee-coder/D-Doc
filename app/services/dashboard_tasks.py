from datetime import datetime, timedelta

from app.thai_utils import thai_today
from sqlalchemy.orm import selectinload
from app.models import MoneyLoan, DisburseMemo, LeaveRequest, TravelRequest


def loan_state(loan, today):
    left = round(float(loan.amount or 0) - sum(float(x.amount or 0) for x in loan.returns), 2)
    if left <= 0.005:
        return 'settled', left
    if not loan.due_date:
        return 'undated', left
    due = loan.due_date.date()
    return ('overdue' if due < today else 'soon' if due <= today + timedelta(days=7) else 'later'), left


def finance_tasks(db, year, today=None):
    today = today or thai_today()
    groups = {key: [] for key in ('overdue', 'soon', 'undated')}
    for loan in db.query(MoneyLoan).options(selectinload(MoneyLoan.returns)).all():
        state, left = loan_state(loan, today)
        if state in groups:
            groups[state].append(dict(title=loan.borrower or 'ไม่ระบุผู้ยืม',
                detail=f'สัญญา {loan.contract_no or "-"} ปีงบ {loan.fiscal_year} คงค้าง {left:,.2f} บาท',
                due=loan.due_date, href=f'/finance/loans?year={loan.fiscal_year}#loan-{loan.id}'))
    cards = []
    for key, label in [('overdue','เงินยืมเกินกำหนด'),('soon','ครบกำหนดวันนี้-7 วันข้างหน้า'),('undated','เงินยืมยังไม่ระบุวันครบกำหนด')]:
        items = sorted(groups[key], key=lambda x: x['due'] or datetime.max)
        cards.append(dict(icon={'overdue':'alert','soon':'clock','undated':'calendar'}[key], label=label, count=len(items), items=items[:5], href=f'/finance/loans?attention={key}', tone='urgent' if key=='overdue' else 'normal'))
    memos = db.query(DisburseMemo).filter(DisburseMemo.fiscal_year==year, DisburseMemo.status.in_(['ร่าง','อนุมัติ'])).order_by(DisburseMemo.id).all()
    cards.append(dict(icon='coins',label=f'บันทึกเบิกจ่ายยังไม่จ่าย ปี {year}', count=len(memos), tone='normal', href=f'/finance/disburse?attention=1&year={year}',
        items=[dict(title=m.subject or m.memo_no or 'บันทึกเบิกจ่าย', detail=m.status, href=f'/finance/disburse/{m.id}') for m in memos[:5]]))
    from app.services.travel_claim import pending
    query=pending(db)
    requests=query.order_by(TravelRequest.submitted_at,TravelRequest.id).limit(5).all()
    cards.append(dict(key='travel-claim',icon='send',feature=True,
        label='คำขอไปราชการรอทำเรื่องเบิก',count=query.count(),tone='travel',
        href='/finance/travel-claims',empty='ยังไม่มีคำขอไปราชการรอทำเรื่องเบิก',
        items=[dict(title=r.person.name if r.person else 'ไม่ระบุผู้ขอ',
                    detail=f'{r.subject or "ไปราชการ"}  งบประมาณ {float(r.budget or 0):,.2f} บาท',
                    action='ทำเรื่องเบิก',href=f'/finance/disburse?travel={r.id}') for r in requests]))
    return cards


def hr_tasks(db):
    cards=[]
    img={('leave','pending'):'leave_wait',('leave','personnel'):'a_wait_dir',('travel','pending'):'trip',('travel','personnel'):'a_wait_dir'}
    for model,path,label,k in [(LeaveRequest,'leave-requests','ใบลา','leave'),(TravelRequest,'travel-requests','ไปราชการ','travel')]:
        for status,stage in [('pending','รอบุคคลตรวจ'),('personnel','รอ ผอ. อนุมัติ')]:
            q=db.query(model).filter(model.status==status)
            rows=q.order_by(model.submitted_at.desc()).limit(5).all()
            items=[dict(title=r.person.name if r.person else 'ไม่ระบุผู้ขอ',
                        detail=(f'{r.leave_type} {(r.days or 0):g} วัน' if k=='leave' else (r.subject or 'ไปราชการ')),
                        action='เปิดดู',href=f'/hr/{path}/{r.id}') for r in rows]
            cards.append(dict(label=f'{label} {stage}',count=q.count(),items=items,tone='normal',
                              img=img[(k,status)],href=f'/hr/{path}?status={status}'))
    return cards

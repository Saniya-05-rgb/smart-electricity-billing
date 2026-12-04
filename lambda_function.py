import json, boto3
from decimal import Decimal
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

db = boto3.resource("dynamodb")
readings = db.Table("Readings")
bills = db.Table("Bills")
RATE = Decimal("7")

H = {"Content-Type": "application/json",
     "Access-Control-Allow-Origin": "*",
     "Access-Control-Allow-Headers": "*"}

PAGE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NexaForge - Smart Meter Billing</title>
<style>
  *{box-sizing:border-box}
  body{font-family:Segoe UI,Arial,sans-serif;background:#f1f5f9;margin:0;color:#0f172a}
  header{background:#0f4c75;color:#fff;padding:18px 24px}
  header h1{margin:0;font-size:22px}
  header p{margin:4px 0 0;font-size:13px;opacity:.85}
  main{max-width:900px;margin:20px auto;padding:0 14px;display:grid;gap:16px}
  .card{background:#fff;border-radius:10px;padding:16px;box-shadow:0 1px 3px rgba(0,0,0,.1)}
  h2{margin:0 0 10px;font-size:17px;color:#0f4c75}
  .row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
  input{padding:9px;border:1px solid #cbd5e1;border-radius:6px;font-size:14px;min-width:120px}
  button{padding:9px 14px;border:0;border-radius:6px;background:#0f4c75;color:#fff;font-size:14px;cursor:pointer}
  button.alt{background:#d97706}
  button.ghost{background:#475569}
  button:hover{opacity:.9}
  table{width:100%;border-collapse:collapse;margin-top:10px;font-size:14px}
  th,td{padding:7px;border-bottom:1px solid #e2e8f0;text-align:left}
  th{background:#e2e8f0}
  #msg{padding:10px;border-radius:6px;font-size:14px;margin-top:10px;display:none;white-space:pre-wrap}
  .ok{background:#dcfce7;color:#166534}
  .dup{background:#fef3c7;color:#92400e}
  .err{background:#fee2e2;color:#991b1b}
  .bill{margin-top:10px;font-size:15px;line-height:1.7}
</style>
</head>
<body>
<header>
  <h1>NexaForge: Smart Meter Billing</h1>
  <p>Serverless on AWS: API Gateway + Lambda + DynamoDB | Idempotent billing</p>
</header>

<main>
    <div class="card">
    <h2>1. Add daily meter reading</h2>
    <div class="row">
      <input id="r_meter" placeholder="Meter ID" value="M1">
      <input id="r_date" type="date" value="2026-12-01">
      <input id="r_units" type="number" placeholder="Units" value="5">
      <button onclick="addReading()">Add reading</button>
      <button class="ghost" onclick="seed()">Add 5 sample days</button>
    </div>
  </div>

  <div class="card">
    <h2>2. Consumption</h2>
    <div class="row">
      <input id="u_meter" placeholder="Meter ID" value="M1">
      <button onclick="showUsage()">Show usage</button>
    </div>
    <div id="usage"></div>
  </div>

  <div class="card">
    <h2>3. Run monthly billing (idempotent)</h2>
    <div class="row">
      <input id="b_meter" placeholder="Meter ID" value="M1">
      <input id="b_month" placeholder="Month YYYY-MM" value="2026-12">
      <button onclick="runBill()">Run billing</button>
      <button class="alt" onclick="runBill3()">Run billing 3 times</button>
      <button class="ghost" onclick="viewBill()">View bill</button>
    </div>
    <div id="bill" class="bill"></div>
  </div>

  <div id="msg"></div>
</main>

<script>
function getApi(){ return ""; }

function show(text, cls){
  const m = document.getElementById("msg");
  m.style.display = "block";
  m.className = cls;
  m.textContent = text;
}

async function call(path, method, body){
  const opt = {method, headers:{"Content-Type":"application/json"}};
  if(body) opt.body = JSON.stringify(body);
  const r = await fetch(getApi() + path, opt);
  return r.json();
}

async function addReading(){
  try{
    const d = await call("/reading","POST",{
      meterId: r_meter.value.trim(),
      date: r_date.value,
      units: Number(r_units.value)
    });
    show(d.status || JSON.stringify(d), d.status && d.status.includes("duplicate") ? "dup":"ok");
  }catch(e){ show("Error: "+e.message,"err"); }
}

async function seed(){
  try{
    const mid = r_meter.value.trim();
    const units = [4,6,5,7,3];
    for(let i=0;i<5;i++){
      await call("/reading","POST",{meterId:mid,date:"2026-12-0"+(i+1),units:units[i]});
    }
    show("5 sample readings added for "+mid+" (Dec 2026, total 25 units)","ok");
  }catch(e){ show("Error: "+e.message,"err"); }
}

async function showUsage(){
  try{
    const d = await call("/usage?meterId="+encodeURIComponent(u_meter.value.trim()),"GET");
    if(d.error){ show(d.error,"err"); return; }
    const rows = (d.readings||[]).sort((a,b)=>a.date.localeCompare(b.date))
      .map(x=>`<tr><td>${x.date}</td><td>${x.units}</td></tr>`).join("");
    usage.innerHTML = `<p><b>Total units: ${d.total_units}</b></p>
      <table><tr><th>Date</th><th>Units</th></tr>${rows}</table>`;
  }catch(e){ show("Error: "+e.message,"err"); }
}

function renderBill(d){
  if(!d.bill){ bill.innerHTML = "No bill found."; return; }
  const b = d.bill;
  bill.innerHTML = `Bill ID: <b>${b.billId}</b><br>Units: <b>${b.units}</b><br>Amount: <b>Rs ${b.amount}</b>`;
}

async function runBill(){
  try{
    const d = await call("/bill","POST",{meterId:b_meter.value.trim(),month:b_month.value.trim()});
    renderBill(d);
    show(d.status || JSON.stringify(d), d.status === "bill created" ? "ok":"dup");
  }catch(e){ show("Error: "+e.message,"err"); }
}

async function runBill3(){
  try{
    let out = [];
    let last;
    for(let i=1;i<=3;i++){
      last = await call("/bill","POST",{meterId:b_meter.value.trim(),month:b_month.value.trim()});
      out.push("Run "+i+": "+last.status);
    }
    renderBill(last);
    show(out.join("\n")+"\nOnly ONE bill exists.","ok");
  }catch(e){ show("Error: "+e.message,"err"); }
}

async function viewBill(){
  try{
    const d = await call("/bill?meterId="+encodeURIComponent(b_meter.value.trim())+"&month="+encodeURIComponent(b_month.value.trim()),"GET");
    renderBill(d);
  }catch(e){ show("Error: "+e.message,"err"); }
}
</script>
</body>
</html>
'''

def res(code, body):
    return {"statusCode": code, "headers": H,
            "body": json.dumps(body, default=str)}

def lambda_handler(event, context):
    method = event.get("httpMethod") or event["requestContext"]["http"]["method"]
    path = event.get("rawPath") or event.get("path", "")
    q = event.get("queryStringParameters") or {}
    if method == "OPTIONS":
        return res(200, {})
    if method == "GET" and path in ("", "/"):
        return {"statusCode": 200,
                "headers": {"Content-Type": "text/html; charset=utf-8"},
                "body": PAGE}
    try:
        if path.endswith("/reading") and method == "POST":
            b = json.loads(event["body"])
            try:
                readings.put_item(
                    Item={"meterId": b["meterId"], "date": b["date"],
                          "units": Decimal(str(b["units"]))},
                    ConditionExpression="attribute_not_exists(meterId)")
                return res(200, {"status": "saved"})
            except ClientError as e:
                if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                    return res(200, {"status": "duplicate reading ignored"})
                raise

        if path.endswith("/usage") and method == "GET":
            r = readings.query(KeyConditionExpression=Key("meterId").eq(q["meterId"]))
            items = r["Items"]
            total = sum(i["units"] for i in items)
            return res(200, {"meterId": q["meterId"], "total_units": total,
                             "readings": items})

        if path.endswith("/bill") and method == "POST":
            b = json.loads(event["body"])
            mid, month = b["meterId"], b["month"]
            bill_id = f"{mid}#{month}"
            r = readings.query(
                KeyConditionExpression=Key("meterId").eq(mid) & Key("date").begins_with(month))
            units = sum(i["units"] for i in r["Items"])
            item = {"billId": bill_id, "meterId": mid, "month": month,
                    "units": units, "amount": units * RATE}
            try:
                bills.put_item(Item=item,
                               ConditionExpression="attribute_not_exists(billId)")
                return res(200, {"status": "bill created", "bill": item})
            except ClientError as e:
                if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                    old = bills.get_item(Key={"billId": bill_id}).get("Item")
                    return res(200, {"status": "duplicate skipped", "bill": old})
                raise

        if path.endswith("/bill") and method == "GET":
            old = bills.get_item(Key={"billId": f"{q['meterId']}#{q['month']}"}).get("Item")
            return res(200, {"bill": old})

        return res(404, {"error": "not found"})
    except Exception as e:
        return res(500, {"error": str(e)})

import json
import time
import datetime
from dotenv import dotenv_values
import boto3

vals = dotenv_values(".env")
ak = vals.get("aws_access_key_id") or vals.get("AWS_ACCESS_KEY_ID")
sk = vals.get("aws_secret_access_key") or vals.get("AWS_SECRET_ACCESS_KEY")
st = vals.get("aws_session_token") or vals.get("AWS_SESSION_TOKEN")
reg = vals.get("AWS_REGION") or "us-east-1"

session = boto3.Session(
    aws_access_key_id=ak,
    aws_secret_access_key=sk,
    aws_session_token=st,
    region_name=reg
)
ecs = session.client("ecs")
logs = session.client("logs")
cw = session.client("cloudwatch")

cluster_name = "web-acquisition-platform-dev"

print("=== 1. ECS SERVICES STATUS ===")
services = ecs.list_services(cluster=cluster_name).get("serviceArns", [])
if services:
    desc_svc = ecs.describe_services(cluster=cluster_name, services=services).get("services", [])
    for s in desc_svc:
        sname = s["serviceName"]
        st_val = s["status"]
        rc = s["runningCount"]
        dc = s["desiredCount"]
        print(f"Service: {sname:<25} Status: {st_val:<8} Running: {rc}/{dc}")
        for ev in s.get("events", [])[:3]:
            print(f"  Event: {ev.get('createdAt')} | {ev.get('message')}")

print("\n=== 2. RUNNING TASKS & HEALTH ===")
running_tasks = ecs.list_tasks(cluster=cluster_name, desiredStatus="RUNNING").get("taskArns", [])
print(f"Running Tasks count: {len(running_tasks)}")
if running_tasks:
    desc_rt = ecs.describe_tasks(cluster=cluster_name, tasks=running_tasks).get("tasks", [])
    for t in desc_rt:
        t_id = t["taskArn"].split("/")[-1]
        print(f"Task: {t_id}")
        print(f"  CreatedAt: {t.get('createdAt')}")
        print(f"  StartedAt: {t.get('startedAt')}")
        print(f"  HealthStatus: {t.get('healthStatus')}")
        for c in t.get("containers", []):
            print(f"  Container: {c.get('name'):<20} Health: {c.get('healthStatus')}")

print("\n=== 3. RECENT STOPPED TASKS (Last 3 hours) ===")
stopped_tasks = ecs.list_tasks(cluster=cluster_name, desiredStatus="STOPPED").get("taskArns", [])
print(f"Stopped Tasks count: {len(stopped_tasks)}")
if stopped_tasks:
    desc_st = ecs.describe_tasks(cluster=cluster_name, tasks=stopped_tasks[:5]).get("tasks", [])
    for t in desc_st:
        t_id = t["taskArn"].split("/")[-1]
        print(f"Stopped Task: {t_id}")
        print(f"  StoppedAt: {t.get('stoppedAt')}")
        print(f"  StopCode: {t.get('stopCode')}")
        print(f"  StoppedReason: {t.get('stoppedReason')}")

print("\n=== 4. CURRENT CPU & MEMORY METRICS (Last 60 mins) ===")
now = datetime.datetime.now(datetime.timezone.utc)
start_t = now - datetime.timedelta(minutes=60)

for metric_name in ["MemoryUtilization", "CPUUtilization"]:
    res = cw.get_metric_data(
        MetricDataQueries=[
            {
                "Id": "m1",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/ECS",
                        "MetricName": metric_name,
                        "Dimensions": [
                            {"Name": "ClusterName", "Value": cluster_name},
                            {"Name": "ServiceName", "Value": "orchestrator"},
                        ]
                    },
                    "Period": 60,
                    "Stat": "Average",
                },
                "ReturnData": True,
            }
        ],
        StartTime=start_t,
        EndTime=now,
    )
    results = res.get("MetricDataResults", [])
    for r in results:
        timestamps = r.get("Timestamps", [])
        values = r.get("Values", [])
        data_points = sorted(zip(timestamps, values), key=lambda x: x[0])
        print(f"\nMetric: {metric_name} (Last 10 mins):")
        for ts, val in data_points[-10:]:
            print(f"  {ts.strftime('%Y-%m-%d %H:%M:%S UTC')} | {val:.2f}%")

print("\n=== 5. RECENT ORCHESTRATOR LOGS / HEALTH CHECKS ===")
q = """
fields @timestamp, @message
| filter @message like /GET \/health/ or @message like /scrape_http_error/ or @message like /scrape_ok/ or @message like /ERROR/ or @message like /error/
| sort @timestamp desc
| limit 20
"""
resp = logs.start_query(
    logGroupName="/web-acquisition-platform-dev/orchestrator",
    startTime=int((now - datetime.timedelta(minutes=30)).timestamp()),
    endTime=int(now.timestamp()),
    queryString=q
)
qid = resp["queryId"]
while True:
    time.sleep(2)
    res = logs.get_query_results(queryId=qid)
    if res["status"] in ["Complete", "Failed", "Cancelled"]:
        results = res.get("results", [])
        print(f"Recent log matches ({len(results)} events):")
        for r in results[:10]:
            ts = next((f["value"] for f in r if f["field"] == "@timestamp"), "")
            msg = next((f["value"] for f in r if f["field"] == "@message"), "")
            print(f"  {ts} | {msg[:180]}")
        break

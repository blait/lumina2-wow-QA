"""GPU server for the Lumine 2 game model. It sits in its own private network: no public address, no inbound rule, out through NAT.
Reached only through SSM.

  uv run python ../infra/lumine.py up | status | log | tunnel | stop | start | destroy      (run from platform/)

It bills while running (roughly $3 to $9 an hour) and stops itself MAX_HOURS after each boot. `destroy` removes everything
this script created. Everything it touches carries the tag Project=game-qa-lumine.
"""
import ipaddress
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

NAME, MAX_HOURS, PORT = "game-qa-lumine", 8, 8100
# Tried in order until one has free capacity: RTX PRO 6000 in Seoul, H100 in Tokyo (about 40 ms away), then smaller ones.
CHOICES = [("ap-northeast-2", "g7e.2xlarge"), ("ap-northeast-1", "p5.4xlarge"), ("ap-northeast-2", "g7e.4xlarge"), ("ap-northeast-1", "g7e.2xlarge"), ("ap-northeast-2", "g7.2xlarge"), ("ap-northeast-2", "g7.4xlarge"), ("ap-northeast-1", "g7.2xlarge")]
WHERE = Path(__file__).with_name(".lumine-region")
REGION = WHERE.read_text().strip() if WHERE.exists() else CHOICES[0][0]
COMMIT = "9dcc7191967d2e84f044a34733f1bb1203b5b4d6"  # LumineResearch/Lumine2 (Apache-2.0)
AMI = "/aws/service/deeplearning/ami/x86_64/base-oss-nvidia-driver-gpu-ubuntu-24.04/latest/ami-id"
TAGS = [{"Key": "Project", "Value": NAME}, {"Key": "Name", "Value": NAME}]
iam = boto3.client("iam")


def use(region: str) -> None:
    global REGION, ec2, ssm
    REGION, ec2, ssm = region, boto3.client("ec2", region_name=region), boto3.client("ssm", region_name=region)


use(REGION)

RELAY = Path(__file__).with_name("relay.py").read_text()
BOOT = f"""#!/bin/bash
exec > /var/log/lumine-setup.log 2>&1
set -ex
cat > /etc/systemd/system/autostop.service <<'U'
[Service]
Type=oneshot
ExecStart=/sbin/shutdown -h now
U
cat > /etc/systemd/system/autostop.timer <<'U'
[Timer]
OnBootSec={MAX_HOURS}h
[Install]
WantedBy=timers.target
U
systemctl daemon-reload; systemctl enable --now autostop.timer
APT="unattended-upgrades.service apt-daily.timer apt-daily-upgrade.timer"
systemctl stop $APT apt-daily.service apt-daily-upgrade.service  # an update restarted the installer half way once; back on at the end
nvidia-smi; ls -d /usr/local/cuda* || true
sudo -iu ubuntu bash -ex <<'S'
git clone https://github.com/LumineResearch/Lumine2 ~/Lumine2
cd ~/Lumine2 && git checkout {COMMIT}
# A new order starts a new session; make its first step a thought. Unpatched, half of all new orders were not considered within 8 s.
sed -i -E 's/^( +self\\.steps_since_thinking(: int)? = )0$/\\11 << 30/; s/^( +self\\.steps_since_thinking(: int)? = )0( +#.*)$/\\11 << 30\\3/' server/sash/server.py && [ $(grep -c "1 << 30" server/sash/server.py) = 2 ]
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH=$HOME/.local/bin:$PATH
for m in Lumine2-EN Lumine2; do uvx --from huggingface_hub hf download LumineResearch/$m --local-dir ~/models/$m; done
cd server
[ -e .venv ] || UV_PYTHON_INSTALL_DIR=$PWD/.install-cache/python UV_MANAGED_PYTHON=1 uv venv -q --python 3.13 --seed .venv
.venv/bin/python -m pip install -q psutil ninja  # flash-attn's build needs it and does not say so
# flash-attn compiles for four GPU generations, one file at a time, by default: hours. Ours only, in parallel: minutes.
export FLASH_ATTN_CUDA_ARCHS=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1 | tr -d .)
export PATH=$PWD/.venv/bin:$PATH  # so that torch finds ninja; without it everything compiles one by one
export CPATH=$(ls -d /usr/local/cuda-13.[03]/include/cccl | tail -1)  # CUDA 13 moved these headers; FlashAttention-3 misses them
export NVCC_THREADS=1 MAX_JOBS=$(( $(nproc) * 3 / 4 ))
bash install.sh --model-path ~/models/Lumine2-EN
S
cat > /etc/systemd/system/lumine.service <<'U'
[Unit]
After=network-online.target
[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/Lumine2/server
Environment=SERVER_HOST=127.0.0.1
ExecStart=/bin/bash start.sh --port 8000 --idle-reset-secs 60
Restart=on-failure
RestartSec=10
[Install]
WantedBy=multi-user.target
U
cat > /home/ubuntu/relay.py <<'U'
{RELAY}
U
sudo -iu ubuntu bash -ec '~/.local/bin/uv venv -q --python 3.12 ~/relay && ~/.local/bin/uv pip install -q --python ~/relay/bin/python av==16.0.1 websockets==15.0.1 pillow==12.0.0'
cat > /etc/systemd/system/relay.service <<'U'
[Service]
User=ubuntu
ExecStart=/home/ubuntu/relay/bin/python /home/ubuntu/relay.py
Restart=always
[Install]
WantedBy=multi-user.target
U
systemctl daemon-reload; systemctl enable --now lumine relay
systemctl start unattended-upgrades.service apt-daily.timer apt-daily-upgrade.timer
echo SETUP-DONE
"""


def find():
    r = ec2.describe_instances(Filters=[{"Name": "tag:Project", "Values": [NAME]}, {"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}])
    return next((i for x in r["Reservations"] for i in x["Instances"]), None)


def up():
    if i := find():
        return print("already exists:", i["InstanceId"], i["State"]["Name"])
    try:
        iam.create_role(RoleName=NAME, AssumeRolePolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]}), Tags=TAGS)
        iam.attach_role_policy(RoleName=NAME, PolicyArn="arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore")
        iam.create_instance_profile(InstanceProfileName=NAME, Tags=TAGS)
        iam.add_role_to_instance_profile(InstanceProfileName=NAME, RoleName=NAME)
        time.sleep(12)
    except ClientError as e:
        if e.response["Error"]["Code"] != "EntityAlreadyExists":
            raise
    for region, kind in CHOICES:
        use(region)
        if i := launch(kind):
            WHERE.write_text(region)
            return print("launched", i["InstanceId"], kind, i["Placement"]["AvailabilityZone"])
    raise SystemExit("서울과 도쿄에 남은 GPU가 없습니다. 잠시 뒤 다시 시도하세요.")


def tag(kind: str) -> list:
    return [{"ResourceType": kind, "Tags": TAGS}]


MINE = [{"Name": "tag:Project", "Values": [NAME]}]


def network() -> tuple[str, list]:
    """Private subnets that go out through NAT, the only way out under VPC Block Public Access (ingress). In our own VPC, or, when the
    account has no room for one, added to the default VPC. Nothing that already exists is changed."""
    have = ec2.describe_subnets(Filters=MINE)["Subnets"]
    if have:
        return have[0]["VpcId"], have
    try:
        vpc = ec2.create_vpc(CidrBlock="10.77.0.0/16", TagSpecifications=tag("vpc"))["Vpc"]["VpcId"]
        ec2.get_waiter("vpc_available").wait(VpcIds=[vpc])
        ec2.modify_vpc_attribute(VpcId=vpc, EnableDnsHostnames={"Value": True})
        igw = ec2.create_internet_gateway(TagSpecifications=tag("internet-gateway"))["InternetGateway"]["InternetGatewayId"]
        ec2.attach_internet_gateway(InternetGatewayId=igw, VpcId=vpc)
        net, used = "10.77.", set()
    except ClientError as e:
        if e.response["Error"]["Code"] != "VpcLimitExceeded":
            raise
        v = ec2.describe_vpcs(Filters=[{"Name": "is-default", "Values": ["true"]}])["Vpcs"][0]
        vpc, net = v["VpcId"], ".".join(v["CidrBlock"].split(".")[:2]) + "."
        igw = ec2.describe_internet_gateways(Filters=[{"Name": "attachment.vpc-id", "Values": [vpc]}])["InternetGateways"][0]["InternetGatewayId"]
        used = {ipaddress.ip_network(s["CidrBlock"]) for s in ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc]}])["Subnets"]}
    free = (c for n in range(250, 0, -1) if not any((c := ipaddress.ip_network(f"{net}{n}.0/24")).overlaps(u) for u in used))
    zones = [z["ZoneName"] for z in ec2.describe_availability_zones(Filters=[{"Name": "zone-type", "Values": ["availability-zone"]}])["AvailabilityZones"]]
    subnet = lambda zone, tags: ec2.create_subnet(VpcId=vpc, CidrBlock=str(next(free)), AvailabilityZone=zone, TagSpecifications=[{"ResourceType": "subnet", "Tags": tags}])["Subnet"]
    edge = subnet(zones[0], [{"Key": "Part", "Value": NAME}, TAGS[1]])["SubnetId"]  # not in MINE: servers never go here
    out, priv = (ec2.create_route_table(VpcId=vpc, TagSpecifications=tag("route-table"))["RouteTable"]["RouteTableId"] for _ in range(2))
    ec2.create_route(RouteTableId=out, DestinationCidrBlock="0.0.0.0/0", GatewayId=igw); ec2.associate_route_table(RouteTableId=out, SubnetId=edge)
    ip = ec2.allocate_address(Domain="vpc", TagSpecifications=tag("elastic-ip"))["AllocationId"]
    nat = ec2.create_nat_gateway(SubnetId=edge, AllocationId=ip, TagSpecifications=tag("natgateway"))["NatGateway"]["NatGatewayId"]
    ec2.get_waiter("nat_gateway_available").wait(NatGatewayIds=[nat])
    ec2.create_route(RouteTableId=priv, DestinationCidrBlock="0.0.0.0/0", NatGatewayId=nat)
    inside = [subnet(z, TAGS) for z in zones]
    for s in inside:
        ec2.associate_route_table(RouteTableId=priv, SubnetId=s["SubnetId"])
    return vpc, inside


def drop_network() -> None:
    """Remove only what carries our tags."""
    nats = [n["NatGatewayId"] for n in ec2.describe_nat_gateways(Filter=[*MINE, {"Name": "state", "Values": ["available", "pending"]}])["NatGateways"]]
    for n in nats:
        ec2.delete_nat_gateway(NatGatewayId=n)
    if nats:
        ec2.get_waiter("nat_gateway_deleted").wait(NatGatewayIds=nats)
    for a in ec2.describe_addresses(Filters=MINE)["Addresses"]:
        ec2.release_address(AllocationId=a["AllocationId"])
    for s in ec2.describe_subnets(Filters=MINE)["Subnets"] + ec2.describe_subnets(Filters=[{"Name": "tag:Part", "Values": [NAME]}])["Subnets"]:
        ec2.delete_subnet(SubnetId=s["SubnetId"])
    for t in ec2.describe_route_tables(Filters=MINE)["RouteTables"]:
        ec2.delete_route_table(RouteTableId=t["RouteTableId"])
    for g in ec2.describe_internet_gateways(Filters=MINE)["InternetGateways"]:
        for v in g["Attachments"]:
            ec2.detach_internet_gateway(InternetGatewayId=g["InternetGatewayId"], VpcId=v["VpcId"])
        ec2.delete_internet_gateway(InternetGatewayId=g["InternetGatewayId"])
    for v in ec2.describe_vpcs(Filters=MINE)["Vpcs"]:
        ec2.delete_vpc(VpcId=v["VpcId"])


def launch(kind: str):
    zones = {o["Location"] for o in ec2.describe_instance_type_offerings(LocationType="availability-zone", Filters=[{"Name": "instance-type", "Values": [kind]}])["InstanceTypeOfferings"]}
    if not zones:
        return None
    vpc, subnets = network()
    subnets = [s for s in subnets if s["AvailabilityZone"] in zones]
    sgs = ec2.describe_security_groups(Filters=[{"Name": "group-name", "Values": [NAME]}, {"Name": "vpc-id", "Values": [vpc]}])["SecurityGroups"]
    sg = sgs[0]["GroupId"] if sgs else ec2.create_security_group(GroupName=NAME, Description="Lumine 2 server: no inbound, SSM only", VpcId=vpc, TagSpecifications=tag("security-group"))["GroupId"]
    ami = ssm.get_parameter(Name=AMI)["Parameter"]["Value"]
    for s in subnets:
        try:
            i = ec2.run_instances(ImageId=ami, InstanceType=kind, MinCount=1, MaxCount=1, UserData=BOOT, IamInstanceProfile={"Name": NAME}, InstanceInitiatedShutdownBehavior="stop",
                                  MetadataOptions={"HttpTokens": "required", "HttpPutResponseHopLimit": 1},
                                  NetworkInterfaces=[{"DeviceIndex": 0, "SubnetId": s["SubnetId"], "Groups": [sg], "AssociatePublicIpAddress": False}],
                                  BlockDeviceMappings=[{"DeviceName": "/dev/sda1", "Ebs": {"VolumeSize": 250, "VolumeType": "gp3", "Throughput": 500, "Iops": 4000, "Encrypted": True, "DeleteOnTermination": True}}],
                                  TagSpecifications=[{"ResourceType": t, "Tags": TAGS} for t in ("instance", "volume")])["Instances"][0]
            return i
        except ClientError as e:
            print(kind, s["AvailabilityZone"], e.response["Error"]["Code"], "" if "Capacity" in e.response["Error"]["Code"] else e.response["Error"]["Message"][:200])
            if e.response["Error"]["Code"] != "InsufficientInstanceCapacity":
                raise
    return None


def sh(cmd: str, wait=60) -> str:
    c = ssm.send_command(InstanceIds=[find()["InstanceId"]], DocumentName="AWS-RunShellScript", Parameters={"commands": [cmd]})["Command"]
    for _ in range(wait):
        time.sleep(1)
        try:
            r = ssm.get_command_invocation(CommandId=c["CommandId"], InstanceId=c["InstanceIds"][0])
        except ClientError:
            continue
        if r["Status"] not in ("Pending", "InProgress", "Delayed"):
            return r["StandardOutputContent"] + r["StandardErrorContent"][-600:]
    return "timeout"


def tunnel():
    plug = shutil.which("session-manager-plugin") or "/usr/local/sessionmanagerplugin/bin/session-manager-plugin"
    if not Path(plug).exists():
        raise SystemExit("session-manager-plugin 이 필요합니다: brew install --cask session-manager-plugin")
    a = {"Target": find()["InstanceId"], "DocumentName": "AWS-StartPortForwardingSession", "Parameters": {"portNumber": [str(PORT)], "localPortNumber": [str(PORT)]}}
    while True:  # Session Manager ends quiet sessions after a while; open a new one until stopped with Ctrl+C
        s = ssm.start_session(**a); s.pop("ResponseMetadata", None)
        subprocess.run([plug, json.dumps(s), REGION, "StartSession", "", json.dumps(a), f"https://ssm.{REGION}.amazonaws.com"])
        time.sleep(2)


def destroy():
    if i := find():
        ec2.terminate_instances(InstanceIds=[i["InstanceId"]]); ec2.get_waiter("instance_terminated").wait(InstanceIds=[i["InstanceId"]])
    for g in ec2.describe_security_groups(Filters=[{"Name": "tag:Project", "Values": [NAME]}])["SecurityGroups"]:
        ec2.delete_security_group(GroupId=g["GroupId"])
    drop_network()
    iam.remove_role_from_instance_profile(InstanceProfileName=NAME, RoleName=NAME); iam.delete_instance_profile(InstanceProfileName=NAME)
    iam.detach_role_policy(RoleName=NAME, PolicyArn="arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"); iam.delete_role(RoleName=NAME)
    print("removed")


if __name__ == "__main__":
    k = sys.argv[1] if len(sys.argv) > 1 else "status"
    if k in ("up", "tunnel", "destroy"):
        globals()[k]()
    elif k == "log":
        print(sh("tail -n 12 /var/log/lumine-setup.log | cut -c1-200; echo ---; journalctl -u lumine -n 12 --no-pager 2>/dev/null | cut -c1-200"))
    elif k in ("start", "stop"):
        print(getattr(ec2, k + "_instances")(InstanceIds=[find()["InstanceId"]])["ResponseMetadata"]["HTTPStatusCode"])
    else:
        i = find(); print("none" if not i else f"{i['InstanceId']} {i['InstanceType']} {i['State']['Name']} since {i['LaunchTime']:%m-%d %H:%M} UTC")

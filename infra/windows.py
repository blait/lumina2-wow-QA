"""Windows game PC in the same private network as the Lumine 2 server: the official Lumine client needs Windows.

  uv run python ../infra/windows.py up | status | log | tunnel | password | stop | start | destroy      (run from platform/)

No public address and no rule that lets anything in from outside. The screen is Amazon DCV, reached through an SSM tunnel at
https://localhost:8443 with the Windows password. `password` decrypts it with the key in ~/.ssh; run it yourself, it is printed.
Destroy this before the Lumine server's network (lumine.py destroy).
"""
import base64
import json
import subprocess
import sys
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

import lumine as L

NAME, KIND, KEY = "game-qa-win", ("g6.2xlarge", "g5.2xlarge", "g6.4xlarge", "g4dn.2xlarge", "g4dn.4xlarge", "g6.xlarge", "g5.xlarge", "g5.4xlarge", "g6e.2xlarge", "g7.2xlarge", "g4dn.xlarge"), Path.home() / ".ssh" / "game-qa-win.pem"
TAGS = [{"Key": "Project", "Value": NAME}, {"Key": "Name", "Value": NAME}]
AMI = "/aws/service/ami-windows-latest/Windows_Server-2022-English-Full-Base"
tag = lambda *kinds: [{"ResourceType": k, "Tags": TAGS} for k in kinds]
DRIVERS = "ec2-windows-nvidia-drivers"

SETUP = r"""<powershell>
$ProgressPreference = 'SilentlyContinue'; $ErrorActionPreference = 'Continue'
Start-Transcript C:\setup.log -Append
function Step($n, $b) { Write-Output "STEP $n $(Get-Date -Format T)"; try { & $b } catch { Write-Output "FAILED $n : $_" } }
Step 'display settings' {
  $k = 'Registry::HKEY_USERS\S-1-5-18\Software\GSettings\com\nicesoftware\dcv\display'; New-Item $k -Force | Out-Null
  New-ItemProperty $k -Name 'console-session-default-layout' -Value "[{'w':1920,'h':1080,'x':0,'y':0}]" -Force | Out-Null
  New-ItemProperty $k -Name 'enable-client-resize' -PropertyType DWord -Value 0 -Force | Out-Null   # the model wants 1920x1080, whatever the viewer's window is
  powercfg /change monitor-timeout-ac 0; powercfg /change standby-timeout-ac 0 }
Step 'dcv' {
  Invoke-WebRequest https://d1uj6qtbmh3dt5.cloudfront.net/nice-dcv-server-x64-Release.msi -OutFile C:\dcv.msi -UseBasicParsing
  Write-Output (Get-AuthenticodeSignature C:\dcv.msi | Select-Object Status, @{n='By';e={$_.SignerCertificate.Subject}} | Out-String)
  Start-Process msiexec '/i C:\dcv.msi /quiet /norestart AUTOMATIC_SESSION_OWNER=Administrator ADDLOCAL=ALL /l*v C:\dcv.log' -Wait }
Step 'lumine client' {
  Invoke-WebRequest https://github.com/LumineResearch/Lumine2/archive/COMMIT.zip -OutFile C:\lumine.zip -UseBasicParsing
  Expand-Archive C:\lumine.zip C:\ -Force; Rename-Item C:\Lumine2-COMMIT C:\Lumine2
  powershell -NoProfile -ExecutionPolicy Bypass -File C:\Lumine2\client\install.ps1 *>&1 | Select-Object -Last 6 }
Step 'battle.net installer' {
  Invoke-WebRequest 'https://downloader.battle.net/download/getInstaller?os=win&installer=Battle.net-Setup.exe' -OutFile 'C:\Users\Public\Desktop\Battle.net-Setup.exe' -UseBasicParsing
  Write-Output (Get-AuthenticodeSignature 'C:\Users\Public\Desktop\Battle.net-Setup.exe' | Select-Object Status, @{n='By';e={$_.SignerCertificate.Subject}} | Out-String) }
Step 'nvidia' {
  $o = Get-S3Object -BucketName BUCKET -KeyPrefix latest -Region us-east-1 | Where-Object { $_.Key -like '*2022*.exe' } | Select-Object -First 1
  Write-Output $o.Key; Copy-S3Object -BucketName BUCKET -Key $o.Key -LocalFile C:\nvidia.exe -Region us-east-1 | Out-Null
  Start-Process C:\nvidia.exe '-s -noreboot' -Wait }
Write-Output 'SETUP-DONE, restarting'; Stop-Transcript; Restart-Computer -Force
</powershell>""".replace("COMMIT", L.COMMIT).replace("BUCKET", DRIVERS)


def find():
    r = L.ec2.describe_instances(Filters=[{"Name": "tag:Project", "Values": [NAME]}, {"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}])
    return next((i for x in r["Reservations"] for i in x["Instances"]), None)


def sh(cmd: str, wait=60) -> str:
    c = L.ssm.send_command(InstanceIds=[find()["InstanceId"]], DocumentName="AWS-RunPowerShellScript", Parameters={"commands": [cmd]})["Command"]
    for _ in range(wait):
        time.sleep(1)
        try:
            r = L.ssm.get_command_invocation(CommandId=c["CommandId"], InstanceId=c["InstanceIds"][0])
        except ClientError:
            continue
        if r["Status"] not in ("Pending", "InProgress", "Delayed"):
            return r["StandardOutputContent"] + r["StandardErrorContent"][-800:]
    return "timeout"


def role() -> None:
    try:
        L.iam.create_role(RoleName=NAME, AssumeRolePolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]}), Tags=TAGS)
        L.iam.attach_role_policy(RoleName=NAME, PolicyArn="arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore")
        L.iam.put_role_policy(RoleName=NAME, PolicyName="read-drivers-and-dcv-license", PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [
            {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": f"arn:aws:s3:::{DRIVERS}"},
            {"Effect": "Allow", "Action": "s3:GetObject", "Resource": [f"arn:aws:s3:::{DRIVERS}/*", f"arn:aws:s3:::dcv-license.{L.REGION}/*"]}]}))
        L.iam.create_instance_profile(InstanceProfileName=NAME, Tags=TAGS)
        L.iam.add_role_to_instance_profile(InstanceProfileName=NAME, RoleName=NAME)
        time.sleep(12)
    except ClientError as e:
        if e.response["Error"]["Code"] != "EntityAlreadyExists":
            raise


def up() -> None:
    if i := find():
        return print("already exists:", i["InstanceId"], i["State"]["Name"])
    role()
    if not KEY.exists():
        k = L.ec2.create_key_pair(KeyName=NAME, KeyType="rsa", TagSpecifications=tag("key-pair"))
        KEY.parent.mkdir(mode=0o700, exist_ok=True); KEY.touch(mode=0o600); KEY.write_text(k["KeyMaterial"])
    vpc, subnets = L.network()
    sgs = L.ec2.describe_security_groups(Filters=[{"Name": "group-name", "Values": [NAME]}, {"Name": "vpc-id", "Values": [vpc]}])["SecurityGroups"]
    sg = sgs[0]["GroupId"] if sgs else L.ec2.create_security_group(GroupName=NAME, Description="Windows game PC: no inbound, SSM only", VpcId=vpc, TagSpecifications=tag("security-group"))["GroupId"]
    ami = L.ssm.get_parameter(Name=AMI)["Parameter"]["Value"]
    for kind in KIND:
        zones = {o["Location"] for o in L.ec2.describe_instance_type_offerings(LocationType="availability-zone", Filters=[{"Name": "instance-type", "Values": [kind]}])["InstanceTypeOfferings"]}
        for s in sorted(subnets, key=lambda s: s["AvailabilityZone"] != "ap-northeast-1c"):  # next to the Lumine server if possible
            if s["AvailabilityZone"] not in zones:
                continue
            try:
                i = L.ec2.run_instances(ImageId=ami, InstanceType=kind, MinCount=1, MaxCount=1, KeyName=NAME, UserData=SETUP, IamInstanceProfile={"Name": NAME}, InstanceInitiatedShutdownBehavior="stop",
                                        MetadataOptions={"HttpTokens": "required", "HttpPutResponseHopLimit": 1},
                                        NetworkInterfaces=[{"DeviceIndex": 0, "SubnetId": s["SubnetId"], "Groups": [sg], "AssociatePublicIpAddress": False}],
                                        BlockDeviceMappings=[{"DeviceName": "/dev/sda1", "Ebs": {"VolumeSize": 200, "VolumeType": "gp3", "Throughput": 400, "Iops": 4000, "Encrypted": True, "DeleteOnTermination": True}}],
                                        TagSpecifications=tag("instance", "volume"))["Instances"][0]
                return print("launched", i["InstanceId"], kind, s["AvailabilityZone"])
            except ClientError as e:
                print(kind, s["AvailabilityZone"], e.response["Error"]["Code"])
                if e.response["Error"]["Code"] != "InsufficientInstanceCapacity":
                    raise
    raise SystemExit("남은 윈도우 GPU 서버가 없습니다")


def tunnel() -> None:
    a = {"Target": find()["InstanceId"], "DocumentName": "AWS-StartPortForwardingSession", "Parameters": {"portNumber": ["8443"], "localPortNumber": ["8443"]}}
    while True:
        s = L.ssm.start_session(**a); s.pop("ResponseMetadata", None)
        subprocess.run(["session-manager-plugin", json.dumps(s), L.REGION, "StartSession", "", json.dumps(a), f"https://ssm.{L.REGION}.amazonaws.com"])
        time.sleep(2)


def password() -> None:
    d = L.ec2.get_password_data(InstanceId=find()["InstanceId"])["PasswordData"].strip()
    if not d:
        raise SystemExit("아직 비밀번호가 만들어지지 않았습니다. 몇 분 뒤 다시 하세요.")
    print("Administrator /", subprocess.run(["openssl", "pkeyutl", "-decrypt", "-inkey", str(KEY)], input=base64.b64decode(d), capture_output=True, check=True).stdout.decode())


def destroy() -> None:
    if i := find():
        L.ec2.terminate_instances(InstanceIds=[i["InstanceId"]]); L.ec2.get_waiter("instance_terminated").wait(InstanceIds=[i["InstanceId"]])
    for g in L.ec2.describe_security_groups(Filters=[{"Name": "tag:Project", "Values": [NAME]}])["SecurityGroups"]:
        for o in L.ec2.describe_security_groups(Filters=[{"Name": "ip-permission.group-id", "Values": [g["GroupId"]]}])["SecurityGroups"]:
            L.ec2.revoke_security_group_ingress(GroupId=o["GroupId"], IpPermissions=[p for p in o["IpPermissions"] if any(u["GroupId"] == g["GroupId"] for u in p["UserIdGroupPairs"])])
        L.ec2.delete_security_group(GroupId=g["GroupId"])
    L.ec2.delete_key_pair(KeyName=NAME); KEY.unlink(missing_ok=True)
    L.iam.remove_role_from_instance_profile(InstanceProfileName=NAME, RoleName=NAME); L.iam.delete_instance_profile(InstanceProfileName=NAME)
    L.iam.delete_role_policy(RoleName=NAME, PolicyName="read-drivers-and-dcv-license"); L.iam.detach_role_policy(RoleName=NAME, PolicyArn="arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"); L.iam.delete_role(RoleName=NAME)
    print("removed")


if __name__ == "__main__":
    k = sys.argv[1] if len(sys.argv) > 1 else "status"
    if k in ("up", "tunnel", "password", "destroy"):
        globals()[k]()
    elif k == "log":
        print(sh("Get-Content C:\\setup.log -Tail 25"))
    elif k in ("start", "stop"):
        print(getattr(L.ec2, k + "_instances")(InstanceIds=[find()["InstanceId"]])["ResponseMetadata"]["HTTPStatusCode"])
    else:
        i = find(); print("none" if not i else f"{i['InstanceId']} {i['InstanceType']} {i['State']['Name']} since {i['LaunchTime']:%m-%d %H:%M} UTC")

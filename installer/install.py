#!/bin/env python3

import copy
import datetime
import grp
import os
import pwd
import time
import urllib.request
import json
import subprocess
import glob

# region Epsilon PYSTDLIB
def RealPath(filePath):
    return os.path.realpath(os.path.expanduser(filePath))
def GetScriptDir():
    return os.path.dirname(RealPath(__file__))
def InstallFile(filePath, contents, mode=0o644, user="~", group="~", binary=False):
    filePath = RealPath(filePath)
    uid = os.getuid() if user == "~" else (int(user[1:]) if user.startswith("+") else pwd.getpwnam(user).pw_uid)
    gid = os.getgid() if group == "~" else (int(group[1:]) if group.startswith("+") else grp.getgrnam(group).gr_gid)
    # open or create file with set mode
    fd = os.open(filePath, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, mode)
    # chown to ensure other users can't set perms
    os.fchown(fd, uid, gid)
    # chmod to ensure correct mode despite umask
    os.fchmod(fd, mode)
    with open(fd, "wb" if binary else "w", encoding=None if binary else "utf-8") as f:
        f.write(contents)
def InstallDirectory(dirPath, mode=0o755, user="~", group="~", andParents=False):
    dirPath = RealPath(dirPath)
    # Parent mode is only set if not exists because otherwise mode on / would be changed
    if andParents and not os.path.exists(os.path.dirname(dirPath)):
        InstallDirectory(os.path.dirname(dirPath), mode=mode, user=user, group=group, andParents=andParents)
    uid = os.getuid() if user == "~" else (int(user[1:]) if user.startswith("+") else pwd.getpwnam(user).pw_uid)
    gid = os.getgid() if group == "~" else (int(group[1:]) if group.startswith("+") else grp.getgrnam(group).gr_gid)
    # create dir if not exists
    if not os.path.isdir(dirPath):
        os.mkdir(dirPath, mode)
    # chown to ensure other users can't set perms
    os.chown(dirPath, uid, gid)
    # chmod to ensure correct mode despite umask
    os.chmod(dirPath, mode)
def ReadFile(filePath, defaultContents=None, binary=False):
    filePath = RealPath(filePath)
    try:
        with open(filePath, "rb" if binary else "r", encoding=None if binary else "utf-8") as f:
            return f.read()
    except FileNotFoundError:
        if defaultContents != None:
            return defaultContents
        else:
            raise
    if defaultContents != None and not os.path.exists(filePath):
        return defaultContents
def SerializeJson(obj, compact=False):
    return json.dumps(obj, separators=(',', ':') if compact else None, indent=None if compact else 4)
def DeserializeJson(jsonString):
    return json.loads(jsonString)
def GetEpoch():
    return time.time()
def FormatEpoch(epoch):
    if epoch == float("inf") or epoch == float("-inf"):
        return "NaN"
    timestamp = datetime.datetime.fromtimestamp(epoch)
    return timestamp.strftime("%I:%M%p %m/%d").lower()
def RunCommand(command, echo=False, capture=False, noerr=False, input=None, check=True, env=None):
    if echo and capture:
        raise Exception("Command cannot be run with both echo and capture.")
    result = subprocess.run(command, stdout=(None if echo else subprocess.PIPE), stderr=(subprocess.DEVNULL if noerr else (None if echo else subprocess.STDOUT)), input=input, env=env, check=False, shell=True, text=True)
    if check and result.returncode != 0:
        raise Exception(f"Sub-process returned non-zero exit code.\nExitCode: {result.returncode}\nCmdLine: {command}{'\n\n' + result.stdout if not echo else ''}")
    if capture and not check:
        return result.stdout.strip(), result.returncode
    elif capture:
        return result.stdout.strip()
    elif not check:
        return result.returncode
    else:
        return
def Fetch(url, headers=None, binary=False):
    if headers == None:
        with urllib.request.urlopen(url) as response:
            payload = response.read()
            if not binary:
                payload = payload.decode(response.headers.get_content_charset() or "utf-8")
            return payload
    else:
        with urllib.request.urlopen(url, headers=headers) as response:
            payload = response.read()
            if not binary:
                payload = payload.decode(response.headers.get_content_charset() or "utf-8")
            return payload
os.chdir(GetScriptDir())
# endregion

def GetKernelDir():
    with open("/proc/sys/kernel/osrelease") as f:
        unamer = f.read().strip()
        return f"/usr/lib/modules/{unamer}"
def FormatBytes(count):
    units = [ "TB", "GB", "MB", "KB" ]
    for i in range(len(units)):
        threshold = 1024 ** (len(units) - i)
        if count >= threshold:
            return f"{count / threshold:.01f}{units[i]}"
    return str(count)

def ParseProcModules(modulesFilePath="/proc/modules"):
    output = []
    with open(modulesFilePath) as f:
        for line in f.read().strip().splitlines():
            modName, memSize, refCount, usedBy, loadState, memOffset = line.split(" ")[:6]
            usedBy = [] if usedBy == "-" else usedBy.removesuffix(",").split(",")
            output.append({ "modName": modName, "memSize": memSize, "refCount": refCount, "usedBy": usedBy, "loadState": loadState, "memOffset": memOffset })
    return output
def AddModuleDependencies(modules):
    modules = copy.deepcopy(modules)
    modulesByName = { module['modName']: module for module in modules }
    for module in modules:
        module['dependencies'] = []
    for module in modules:
        for usedByName in module['usedBy']:
            modulesByName[usedByName]['dependencies'].append(module['modName'])
    return modules
def SortModules(modules):
    modulesByName = { module['modName']: module for module in modules }
    sortedModules = []
    def insertMod(module):
        for dependencyName in module['dependencies']:
            if dependencyName in modulesByName:
                insertMod(modulesByName[dependencyName])
        if module['modName'] in modulesByName:
            del modulesByName[module['modName']]
            sortedModules.append(module)
    while(len(modulesByName) > 0):
        insertMod(list(modulesByName.values())[0])
    return sortedModules
def AddModuleFilePaths(modules, kernelDir=None):
    modules = copy.deepcopy(modules)
    if kernelDir == None:
        kernelDir = GetKernelDir()
    modulesDepFilePath = os.path.join(kernelDir, "modules.dep")
    modPaths = {}
    with open(modulesDepFilePath) as f:
        modulesDep = f.read().strip()
        for filePath in modulesDep.splitlines():
            filePath = os.path.join(kernelDir, filePath.partition(":")[0])
            fileModName = os.path.basename(filePath).partition(".")[0].replace("-", "_")
            modPaths[fileModName] = filePath
    for module in modules:
        if not module['modName'] in modPaths:
            raise Exception(f"Matching file path could not be found for module {module['modName']}.")
        else:
            module['filePath'] = modPaths[module['modName']]
    return modules

def ParseLoadedFirmware(firmwareDir="/usr/lib/firmware"):
    firmwares = []
    dmesg = RunCommand("dmesg", capture=True)
    for line in dmesg.splitlines():
        if " Loaded FW: " in line:
            line = line.partition(" Loaded FW: ")[2]
            firmwareName = line.split(" ")[0].removesuffix(',')
            filePath = glob.glob(os.path.join(firmwareDir, f"{firmwareName}*"))[0]
            inMemHash = line.split(" ")[2].removesuffix(",")
            firmwares.append({ "filePath": filePath, "inMemHash": inMemHash })
    return firmwares

def InstallBase(baseDirPath):
    InstallDirectory(baseDirPath)
    
    InstallDirectory(os.path.join(baseDirPath, "proc"))
    InstallDirectory(os.path.join(baseDirPath, "sys"))
    InstallDirectory(os.path.join(baseDirPath, "dev"))

    InstallDirectory(os.path.join(baseDirPath, "usr"))
    InstallDirectory(os.path.join(baseDirPath, "usr/bin"))
    InstallDirectory(os.path.join(baseDirPath, "usr/lib"))
    
    RunCommand(f"ln -s usr/bin \'{os.path.join(baseDirPath, 'bin')}\'")
    RunCommand(f"ln -s usr/bin \'{os.path.join(baseDirPath, 'sbin')}\'")
    RunCommand(f"ln -s bin \'{os.path.join(baseDirPath, 'usr/sbin')}\'")
    RunCommand(f"ln -s usr/lib \'{os.path.join(baseDirPath, 'lib')}\'")
    RunCommand(f"ln -s usr/lib \'{os.path.join(baseDirPath, 'lib64')}\'")
    RunCommand(f"ln -s lib \'{os.path.join(baseDirPath, 'usr/lib64')}\'")

InstallDirectory("/tmp/MysteryInstaller")

import sys
InstallDirectory("/tmp/MysteryInstaller/efimnt")
partitions = RunCommand(f"lsblk --filter \'TYPE == \"part\"\' --paths --noheadings --output NAME", capture=True).splitlines()
thisEfiPartition = RunCommand(f"findmnt /boot --noheadings --output SOURCE", capture=True)
for partition in partitions:
    if partition == thisEfiPartition:
        continue
    partitionType = RunCommand(f"lsblk --noheadings --output PARTTYPE \'{partition}\'", capture=True)
    if partitionType != "c12a7328-f81f-11d2-ba4b-00a0c93ec93b":
        continue
    print(partition)
    RunCommand(f"mount \'{partition}\' /tmp/MysteryInstaller/efimnt")
    RunCommand(f"umount /tmp/MysteryInstaller/efimnt")
sys.exit(0)

print("Locating Kernel...")
kernelDir = GetKernelDir()
firmwareDir="/usr/lib/firmware"

print("Parsing Needed Modules...")
modules = ParseProcModules()
print("Parsing Module Dependencies...")
modules = AddModuleDependencies(modules)
print("Parsing Module File Paths...")
modules = AddModuleFilePaths(modules, kernelDir=kernelDir)
print("Sorting Module Dependency Tree...")
modules = SortModules(modules)

print("Sorting Needed Firmware...")
firmwares = ParseLoadedFirmware(firmwareDir=firmwareDir)

if os.path.isdir("/tmp/MysteryInstaller/cpio"):
    print("Resetting cpio Folder...")
    RunCommand("rm -rf /tmp/MysteryInstaller/cpio")
print("Installing Base cpio Folder Structure...")
InstallBase("/tmp/MysteryInstaller/cpio")

print("Installing cpio Modules...")
InstallDirectory("/tmp/MysteryInstaller/cpio/usr/lib/modules")
modList = ""
modulesSize = 0
for module in modules:
    modulesSize += os.stat(module['filePath']).st_size

    relPath = os.path.relpath(module['filePath'], kernelDir)
    
    dirPath = os.path.dirname(relPath)
    InstallDirectory(os.path.join("/tmp/MysteryInstaller/cpio/usr/lib/modules", dirPath), andParents=True)
    
    targetPath = os.path.join('/tmp/MysteryInstaller/cpio/usr/lib/modules', relPath)
    RunCommand(f"cp \'{module['filePath']}\' \'{targetPath}\'")
    if targetPath.endswith(".zst"):
        targetPathCompressed = targetPath
        targetPath = targetPathCompressed.removesuffix(".zst")
        RunCommand(f"zstd -d --rm -f \'{targetPathCompressed}\' -o \'{targetPath}\'")
    modList += targetPath.removeprefix("cpio") + "\n"
InstallFile("/tmp/MysteryInstaller/cpio/modlist", modList)

print("Installing cpio Firmware...")
InstallDirectory("/tmp/MysteryInstaller/cpio/usr/lib/firmware")
firmwaresSize = 0
for firmware in firmwares:
    firmwaresSize += os.stat(firmware['filePath']).st_size

    relPath = os.path.relpath(firmware['filePath'], firmwareDir)
    
    dirPath = os.path.dirname(relPath)
    InstallDirectory(os.path.join("/tmp/MysteryInstaller/cpio/usr/lib/firmware", dirPath), andParents=True)

    targetPath = os.path.join('/tmp/MysteryInstaller/cpio/usr/lib/firmware', relPath)
    RunCommand(f"cp \'{firmware['filePath']}\' \'{targetPath}\'")
    if targetPath.endswith(".zst"):
        targetPathCompressed = targetPath
        targetPath = targetPathCompressed.removesuffix(".zst")
        RunCommand(f"zstd -d --rm -f \'{targetPathCompressed}\' -o \'{targetPath}\'")

print("Installing cpio Kernel...")
kernelPath = os.path.join(GetKernelDir(), "vmlinuz")
kernelSize = os.stat(kernelPath).st_size

print("Installing cpio Busybox...")
busyboxSize = os.stat("/usr/bin/busybox").st_size
RunCommand(f"cp \'/usr/bin/busybox\' \'/tmp/MysteryInstaller/cpio/usr/bin/busybox\'")
for appletName in RunCommand("busybox --list", capture=True).splitlines():
    targetPath = os.path.join('/tmp/MysteryInstaller/cpio/usr/bin', appletName)
    if not os.path.exists(targetPath):
        RunCommand(f"ln -s busybox \'{targetPath}\'")

print("Installing cpio Payload...")
mysterySize = os.stat("mystery").st_size
RunCommand(f"cp \'mystery\' \'/tmp/MysteryInstaller/cpio/mystery\'")

print("Installing cpio Init...")
initSize = os.stat("init").st_size
RunCommand(f"cp \'init\' \'/tmp/MysteryInstaller/cpio/init\'")

totalSize = modulesSize + firmwaresSize + kernelSize + busyboxSize + mysterySize + initSize
print(f"modules: {FormatBytes(modulesSize)}, firmware: {FormatBytes(firmwaresSize)}, kernel: {FormatBytes(kernelSize)}, busybox: {FormatBytes(busyboxSize)}, mystery: {FormatBytes(mysterySize)}, init: {FormatBytes(initSize)}, total: {FormatBytes(totalSize)}")

print("Making cpio Image...")
RunCommand(f"cd /tmp/MysteryInstaller/cpio && find . -print | cpio -ov --format=newc --owner=+0:+0 --file='/tmp/MysteryInstaller/mystery.img'")
RunCommand("rm -rf /tmp/MysteryInstaller/cpio")

print("Compressing cpio Image...")
RunCommand(f"zstd --rm -f /tmp/MysteryInstaller/mystery.img")

print("Making EFI Executable...")
ukifyConf = f"""[UKI]
Cmdline=quite
Linux={kernelPath}
Initrd=/tmp/MysteryInstaller/mystery.img.zst
"""
InstallFile("/tmp/MysteryInstaller/ukify.conf", ukifyConf)
RunCommand(f"ukify -c /tmp/MysteryInstaller/ukify.conf build -o /tmp/MysteryInstaller/mystery.efi")
print(f"Final Size: {FormatBytes(os.stat("/tmp/MysteryInstaller/mystery.efi").st_size)}")
RunCommand(f"rm \'/tmp/MysteryInstaller/mystery.img.zst\'")

print("Done!")

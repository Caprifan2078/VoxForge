"""Pinned WDK compile-only overlay; no installation or audio access.

The original Microsoft sample is MS-PL. Retain its LICENSE and notices.
"""
import hashlib
import pathlib
import re
import subprocess
import sys

REV = "bc620750290b6bd463a8168ade5e54255ab9cac7"
BASE = "audio/simpleaudiosample/Source/Main/"
PINS = {
    "adapter.cpp": "a66ee5a29a74f39b8cfa38d920135c6f92f97d21",
    "minwavertstream.h": "0124cab2d387349dabe8add64701fcbd86d5abdb",
    "minwavertstream.cpp": "c189c9390838013b8b40183ecf874f5dacda82ae",
    "SimpleAudioSample.inx": "db2b62c1e0c161b9562c838c14f74e58543d6c2d",
    "Main.vcxproj": "b569da4df21ee8e4784d5260ad315cd5733a4631",
}

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("unexpected anchor: " + old[:100])
    return text.replace(old, new, 1)

def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])

def original(root, name):
    data = git(root, "show", REV + ":" + BASE + name)
    actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if actual != PINS[name]:
        raise ValueError("upstream blob changed: " + name)
    return data.decode("utf-8").replace("\r\n", "\n")

def body(part, new):
    start = part.index("\n{")
    end = part.index("\n}", start)
    return part[:start] + "\n" + new + part[end+2:]

def overlay(files):
    files = dict(files)
    inf = re.sub("SimpleAudioSample", "VoxForgeVirtualMicLab", files["SimpleAudioSample.inx"], flags=re.I)
    for old,new in (
        ('ProviderName = "TODO-Set-Provider"', 'ProviderName = "VoxForge Lab"'),
        ('MfgName      = "TODO-Set-Manufacturer"', 'MfgName      = "VoxForge Lab"'),
        ('MsCopyRight  = "TODO-Set-Copyright"', 'MsCopyRight  = "Microsoft sample; VoxForge lab modifications"'),
        ("Virtual Audio Device (WDM) - Simple Audio Sample Driver", "VoxForge Virtual Audio Lab Driver"),
        ("Virtual Audio Device (WDM) - Simple Audio Sample", "VoxForge Virtual Audio Lab"),
        ("Simple Audio Sample Wave Speaker", "VoxForge Lab Input"),
        ("Simple Audio Sample Topology Speaker", "VoxForge Lab Input"),
        ("Simple Audio Sample Wave Microphone Array - Front", "VoxForge Lab Microphone"),
        ("Simple Audio Sample Topology Microphone Array - Front", "VoxForge Lab Microphone"),
    ):
        inf = replace_once(inf,old,new)
    # Never claim the original sample's DRM trust attributes.
    inf = replace_once(inf, "[SignatureAttributes]\nVoxForgeVirtualMicLab.sys=SignatureAttributes.DRM\n\n[SignatureAttributes.DRM]\nDRMLevel=1300\n\n[SignatureAttributes.PETrust]\nPETrust=true\n\n", "")
    if "ROOT\\VoxForgeVirtualMicLab" not in inf:
        raise ValueError("missing isolated root ID")
    # Both virtual endpoints must be explicitly selected per application;
    # Windows must not silently route unrelated system audio to the lab.
    association = r"HKR,EP\0,%PKEY_AudioEndpoint_Association%,,%KSNODETYPE_ANY%"
    if inf.count(association)!=2:
        raise ValueError("unexpected endpoint association count")
    inf=inf.replace(association,association+"\n"+r"HKR,EP\0,%PKEY_AudioDevice_NeverSetAsDefaultEndpoint%,0x00010001,0x00000307")
    inf=replace_once(inf,'[Strings]','[Strings]\nPKEY_AudioDevice_NeverSetAsDefaultEndpoint = "{F3E80BEF-1723-4FF2-BCC4-7F83DC5E46D4},3"')
    inf=replace_once(inf,'MicArray1CustomName= "Internal Microphone Array - Front"','MicArray1CustomName= "VoxForge Lab Microphone"')
    from validate_inf_policy import check
    check(inf)
    files["SimpleAudioSample.inx"] = inf
    project = files["Main.vcxproj"]
    if project.count("<TargetName>SimpleAudioSample</TargetName>") != 4:
        raise ValueError("unexpected target names")
    files["Main.vcxproj"] = project.replace("<TargetName>SimpleAudioSample</TargetName>", "<TargetName>VoxForgeVirtualMicLab</TargetName>")
    adapter = files["adapter.cpp"]
    adapter = replace_once(adapter, '    DPF(D_VERBOSE, ("DoNotCreateDataFiles: %u", g_DoNotCreateDataFiles));', '    g_DoNotCreateDataFiles = 1; // lab never writes PCM files\n    DPF(D_VERBOSE, ("DoNotCreateDataFiles: %u", g_DoNotCreateDataFiles));')
    adapter = replace_once(adapter, 'extern "C" DRIVER_INITIALIZE DriverEntry;', 'extern "C" void VoxInitializeRoute();\nextern "C" DRIVER_INITIALIZE DriverEntry;')
    adapter = replace_once(adapter, '    DPF(D_TERSE, ("[DriverEntry]"));', '    DPF(D_TERSE, ("[DriverEntry]"));\n    VoxInitializeRoute();')
    files["adapter.cpp"] = adapter
    stream_header = replace_once(files["minwavertstream.h"], "    ULONG                       m_ulContentId;", "    ULONG                       m_ulContentId;\n    volatile LONG               m_voxBlocked;\n    voxmic::RenderPackets       m_voxPackets;")
    files["minwavertstream.h"] = '#include "vox_render_packets.h"\n'+stream_header
    src = files["minwavertstream.cpp"]
    src = replace_once(src, '#include "minwavertstream.h"', '#include "minwavertstream.h"\n#include "vox_wdk_route.h"')
    # Quiesce the sample's timer before freeing resources accessed by its
    # callback. The upstream destructor frees m_pMiniport/m_pWfExt first.
    start = src.index("CMiniportWaveRTStream::~CMiniportWaveRTStream")
    end = src.index("} // ~CMiniportWaveRTStream",start)
    destructor = src[start:end]
    timer_start = destructor.index("    if (m_pNotificationTimer)")
    flush = "    KeFlushQueuedDpcs();"
    timer_end = destructor.index(flush,timer_start)+len(flush)
    destructor = destructor[:timer_start]+destructor[timer_end:]
    quiesce = """    PAGED_CODE();
    VoxStop(this);
    if (m_pNotificationTimer)
    {
        ExDeleteTimer(m_pNotificationTimer,TRUE,TRUE,NULL);
        m_pNotificationTimer=NULL;
    }
    KeFlushQueuedDpcs();
    if (NULL != m_pMiniport)"""
    destructor = replace_once(destructor, "    PAGED_CODE();\n    if (NULL != m_pMiniport)", quiesce)
    if not destructor.index("ExDeleteTimer") < destructor.index("KeFlushQueuedDpcs") < destructor.index("m_pMiniport->Release()") < destructor.index("ExFreePoolWithTag( m_pWfExt"):
        raise ValueError("unexpected destructor resource order")
    src = src[:start]+destructor+src[end:]
    # A late timer invocation for a stopped/unallocated stream has no work.
    src = replace_once(src, "    KeAcquireSpinLock(&_this->m_PositionSpinLock, &oldIrql);\n\n    qpc = KeQueryPerformanceCounter(&qpcFrequency);",
        "    KeAcquireSpinLock(&_this->m_PositionSpinLock, &oldIrql);\n"
        "    if(_this->m_KsState!=KSSTATE_RUN||!_this->m_pDmaBuffer||!_this->m_ulDmaBufferSize){\n"
        "        KeReleaseSpinLock(&_this->m_PositionSpinLock,oldIrql);return;\n"
        "    }\n\n    qpc = KeQueryPerformanceCounter(&qpcFrequency);")
    src = replace_once(src, "    m_ulContentId = 0;", "    m_ulContentId = 0;\n    m_voxBlocked = 0;")
    src = replace_once(src, "    // Spew an event for a pin state change request from portcls", "    if (State_ != KSSTATE_RUN) VoxStop(this);\n    // Spew an event for a pin state change request from portcls")
    src = replace_once(src, "        case KSSTATE_RUN:\n            // Start DMA", "        case KSSTATE_RUN:\n            if (VoxFormat(m_pWfExt,!!m_bCapture)) VoxStart(m_pMiniport->GetAdapterCommObj(),this,!!m_bCapture,&m_voxBlocked);\n            // Start DMA")
    src = replace_once(src, "VOID CMiniportWaveRTStream::UpdatePosition\n(\n    _In_ LARGE_INTEGER ilQPC\n)\n{", "VOID CMiniportWaveRTStream::UpdatePosition\n(\n    _In_ LARGE_INTEGER ilQPC\n)\n{\n    if (!m_pDmaBuffer || !m_ulDmaBufferSize) return;")
    src = replace_once(src, "        if (!g_DoNotCreateDataFiles)\n        {\n            // Read from buffer and write to a file.\n            ReadBytes(ByteDisplacement);\n        }", "        ReadBytes(ByteDisplacement); // bounded lab route only")
    # Bound the mapped DMA allocation and refuse invalid notification geometry.
    src = replace_once(src, "    ULONG ulBufferDurationMs = 0;", 
        "    if(!m_pWfExt||!VoxFormat(m_pWfExt,!!m_bCapture)||!NotificationCount_||"
        "!voxmic::dmaRequest(RequestedSize_,m_pWfExt->Format.nBlockAlign,NotificationCount_))"
        "return STATUS_INVALID_PARAMETER;\n    ULONG ulBufferDurationMs = 0;")
    src = replace_once(src, "    if ((0 == RequestedSize_) || (RequestedSize_ < m_pWfExt->Format.nBlockAlign))",
        "    if(!m_pWfExt||!VoxFormat(m_pWfExt,!!m_bCapture)||"
        "!voxmic::dmaRequest(RequestedSize_,m_pWfExt->Format.nBlockAlign,0))"
        "return STATUS_INVALID_PARAMETER;\n"
        "    if ((0 == RequestedSize_) || (RequestedSize_ < m_pWfExt->Format.nBlockAlign))")
    mapping = "    m_pDmaBuffer = (BYTE*)m_pPortStream->MapAllocatedPages(pBufferMdl, MmCached);"
    if src.count(mapping)!=2:
        raise ValueError("unexpected DMA mapping anchors")
    src = src.replace(mapping, mapping+
        "\n    if(!m_pDmaBuffer){m_pPortStream->FreePagesFromMdl(pBufferMdl);return STATUS_INSUFFICIENT_RESOURCES;}"
        "\n    RtlZeroMemory(m_pDmaBuffer,RequestedSize_);")
    # PortCls owns the MDL; detach the mapped pointer under the same lock
    # used by position updates, then unmap at passive level. Control callbacks
    # are assumed serialized by PortCls; this is not a general concurrent allocator.
    for name in ("FreeBufferWithNotification", "FreeAudioBuffer"):
        start = src.index("VOID CMiniportWaveRTStream::"+name)
        end = src.index("\n}",start)+2
        old = src[start:end]
        new = body(old, """{
    UNREFERENCED_PARAMETER(Size_);
    PAGED_CODE();
    if(!Mdl_)return;
    KIRQL oldIrql;
    KeAcquireSpinLock(&m_PositionSpinLock,&oldIrql);
    BYTE* detached=m_pDmaBuffer;
    m_pDmaBuffer=NULL;
    m_ulDmaBufferSize=0;
    m_ulNotificationsPerBuffer=0;
    m_ulNotificationIntervalMs=0;
    VoxStop(this);
    KeReleaseSpinLock(&m_PositionSpinLock,oldIrql);
    if(m_pNotificationTimer)ExCancelTimer(m_pNotificationTimer,NULL);
    if(detached)m_pPortStream->UnmapAllocatedPages(detached,Mdl_);
    m_pPortStream->FreePagesFromMdl(Mdl_);
}""")
        if not new.index("m_pDmaBuffer=NULL") < new.index("KeReleaseSpinLock") < new.index("UnmapAllocatedPages") < new.index("FreePagesFromMdl"):
            raise ValueError("unexpected buffer release order")
        src = src[:start]+new+src[end:]
    # Reject RUN without a mapped buffer before registering the route.
    src = replace_once(src, "        case KSSTATE_RUN:\n            if (VoxFormat", 
        "        case KSSTATE_RUN:\n            if(!m_pDmaBuffer||!m_ulDmaBufferSize||!m_pNotificationTimer)"
        "return STATUS_INVALID_DEVICE_STATE;\n            if (VoxFormat")
    # Stop publishes non-running state while holding the position lock.
    # This prevents a late timer tick from advancing the reset position.
    src = replace_once(src, "            // Reset DMA\n", 
        "            m_KsState=KSSTATE_STOP;\n            // Reset DMA\n")
    src = replace_once(src, "            // Wait until all work items are completed.",
        "            if(m_pNotificationTimer)ExCancelTimer(m_pNotificationTimer,NULL);\n"
        "            // Wait until all work items are completed.")
    # Keep packet geometry, state and counters stable through the whole
    # read/write packet operation, including concurrent buffer detachment.
    start = src.index("NTSTATUS CMiniportWaveRTStream::GetReadPacket")
    end = src.index("NTSTATUS CMiniportWaveRTStream::SetWritePacket",start)
    read = src[start:end]
    read = replace_once(read,"    ULONG availablePacketNumber;","    VoxPositionGuard guard(&m_PositionSpinLock);\n    ULONG availablePacketNumber;")
    read = replace_once(read,"    if (m_ulNotificationsPerBuffer == 0)","    if (!m_pDmaBuffer || !m_ulDmaBufferSize || !m_ulNotificationsPerBuffer)")
    read = replace_once(read,"    KIRQL oldIrql;\n    KeAcquireSpinLock(&m_PositionSpinLock, &oldIrql);\n\n","")
    read = replace_once(read,"    KeReleaseSpinLock(&m_PositionSpinLock, oldIrql);\n\n","")
    read = replace_once(read,"    LONGLONG packetCounter = m_llPacketCounter;","    LONGLONG packetCounter = m_llPacketCounter;\n    if(packetCounter<=0||m_ullPerformanceCounterFrequency.QuadPart<=0)return STATUS_DEVICE_NOT_READY;")
    a_clock=read.index("    ULONGLONG linearPositionOfAvailablePacket")
    b_clock=read.index("    *PerformanceCounterValue = timeOfAvailablePacketInQpc;",a_clock)
    read = read[:a_clock]+"""    voxmic::U64 timeOfAvailablePacketInQpc=0;
    if(!voxmic::packetQpc(static_cast<voxmic::U64>(packetCounter),
        m_ulDmaBufferSize/m_ulNotificationsPerBuffer,ullLinearPosition,
        hnsElapsedTimeCarryForward,m_ulDmaMovementRate,ullDmaTimeStamp,
        static_cast<voxmic::U64>(m_ullPerformanceCounterFrequency.QuadPart),
        timeOfAvailablePacketInQpc))return STATUS_DEVICE_NOT_READY;
"""+read[b_clock:]
    src = src[:start]+read+src[end:]
    start = src.index("NTSTATUS CMiniportWaveRTStream::SetWritePacket")
    end = src.index("NTSTATUS CMiniportWaveRTStream::GetOutputStreamPresentationPosition",start)
    write=src[start:end]
    write=replace_once(write,"    UNREFERENCED_PARAMETER(EosPacketLength);","    VoxPositionGuard guard(&m_PositionSpinLock);\n    UNREFERENCED_PARAMETER(EosPacketLength);")
    write=replace_once(write,"    if (m_ulNotificationsPerBuffer == 0)","    if (!m_pDmaBuffer || !m_ulDmaBufferSize || !m_ulNotificationsPerBuffer)")
    write=replace_once(write,"    KIRQL oldIrql;\n    KeAcquireSpinLock(&m_PositionSpinLock, &oldIrql);\n","")
    write=replace_once(write,"    KeReleaseSpinLock(&m_PositionSpinLock, oldIrql);\n\n","")
    write=replace_once(write,"        KeAcquireSpinLock(&m_PositionSpinLock, &oldIrql);\n","")
    write=replace_once(write,"        KeReleaseSpinLock(&m_PositionSpinLock, oldIrql);\n","")
    if "KeAcquireSpinLock" in read or "KeAcquireSpinLock" in write or "KeReleaseSpinLock" in read or "KeReleaseSpinLock" in write:
        raise ValueError("unexpected nested packet lock")
    src=src[:start]+write+src[end:]
    # Notification list is shared with TimerNotifyRT at DISPATCH_LEVEL.
    # Allocate/free at PASSIVE_LEVEL; publish/remove under position lock.
    start=src.index("NTSTATUS CMiniportWaveRTStream::RegisterNotificationEvent")
    end=src.index("NTSTATUS CMiniportWaveRTStream::GetClockRegister",start)
    events=src[start:end]
    a_events=events.index("    // Fail if the notification event")
    b_events=events.index("    return STATUS_SUCCESS;",a_events)
    events=events[:a_events]+"""    if(!NotificationEvent_){
        ExFreePoolWithTag(nleNew,MINWAVERTSTREAM_POOLTAG);
        return STATUS_INVALID_PARAMETER;
    }
    bool duplicate=false;
    {
        VoxPositionGuard guard(&m_PositionSpinLock);
        for(auto current=m_NotificationList.Flink;current!=&m_NotificationList;current=current->Flink){
            auto entry=CONTAINING_RECORD(current,NotificationListEntry,ListEntry);
            if(entry->NotificationEvent==NotificationEvent_){duplicate=true;break;}
        }
        if(!duplicate)InsertTailList(&m_NotificationList,&nleNew->ListEntry);
    }
    if(duplicate){ExFreePoolWithTag(nleNew,MINWAVERTSTREAM_POOLTAG);return STATUS_UNSUCCESSFUL;}
"""+events[b_events:]
    a_events=events.index("    if (!IsListEmpty",events.index("NTSTATUS CMiniportWaveRTStream::UnregisterNotificationEvent"))
    b_events=events.index("    return STATUS_NOT_FOUND;",a_events)
    events=events[:a_events]+"""    NotificationListEntry* detached=nullptr;
    {
        VoxPositionGuard guard(&m_PositionSpinLock);
        for(auto current=m_NotificationList.Flink;current!=&m_NotificationList;current=current->Flink){
            auto entry=CONTAINING_RECORD(current,NotificationListEntry,ListEntry);
            if(entry->NotificationEvent==NotificationEvent_){RemoveEntryList(current);detached=entry;break;}
        }
    }
    if(detached){ExFreePoolWithTag(detached,MINWAVERTSTREAM_POOLTAG);return STATUS_SUCCESS;}
"""+events[b_events:]
    src=src[:start]+events+src[end:]
    # Timer callbacks can be coalesced or delayed. Derive packet number
    # directly from linear position after update, instead of incrementing once.
    start=src.index("    qpc = KeQueryPerformanceCounter(&qpcFrequency);",src.index("    KeAcquireSpinLock(&_this->m_PositionSpinLock, &oldIrql);"))
    end=src.index("    if (_this->m_KsState != KSSTATE_RUN)",start)
    src=src[:start]+"""    qpc = KeQueryPerformanceCounter(&qpcFrequency);
    _this->UpdatePosition(qpc);
    if(!_this->m_bEoSReceived){
        voxmic::U64 completed=0;
        if(!voxmic::completedPackets(_this->m_ullLinearPosition,
            _this->m_ulDmaBufferSize,_this->m_ulNotificationsPerBuffer,completed))goto End;
        if(completed>static_cast<voxmic::U64>(_this->m_llPacketCounter)){
            _this->m_llPacketCounter=static_cast<LONGLONG>(completed);
            bufferCompleted=TRUE;
        }
    }
    if(!bufferCompleted&&!_this->m_bLastBufferRendered)goto End;

"""+src[end:]
    # Only event-driven render packets explicitly committed by PortCls may
    # enter the route. Non-notification render is unsupported in this lab.
    src=replace_once(src,"    m_voxBlocked = 0;","    m_voxBlocked = 0;\n    m_voxPackets.reset();")
    src=replace_once(src,"            m_KsState=KSSTATE_STOP;","            m_KsState=KSSTATE_STOP;\n            m_voxPackets.reset();")
    src=replace_once(src,"    m_ulNotificationIntervalMs=0;\n    VoxStop(this);","    m_ulNotificationIntervalMs=0;\n    m_voxPackets.reset();\n    VoxStop(this);") if src.count("    m_ulNotificationIntervalMs=0;\n    VoxStop(this);")==1 else src.replace("    m_ulNotificationIntervalMs=0;\n    VoxStop(this);","    m_ulNotificationIntervalMs=0;\n    m_voxPackets.reset();\n    VoxStop(this);")
    # Allocation without notification is allowed for capture, but never render.
    src=replace_once(src,"    if(!m_pWfExt||!VoxFormat(m_pWfExt,!!m_bCapture)||!voxmic::dmaRequest(RequestedSize_,m_pWfExt->Format.nBlockAlign,0))",
        "    if(!m_bCapture||!m_pWfExt||!VoxFormat(m_pWfExt,true)||!voxmic::dmaRequest(RequestedSize_,m_pWfExt->Format.nBlockAlign,0))")
    # The generated write callback is already protected by position lock.
    start=src.index("NTSTATUS CMiniportWaveRTStream::SetWritePacket")
    end=src.index("NTSTATUS CMiniportWaveRTStream::GetOutputStreamPresentationPosition",start)
    write=src[start:end]
    write=replace_once(write,"    ULONG expectedPacket = LODWORD(currentPacket);","    if(currentPacket<0)return STATUS_INVALID_DEVICE_STATE;\n    auto absolutePacket=static_cast<unsigned long long>(currentPacket);\n    ULONG expectedPacket = LODWORD(currentPacket);")
    write=replace_once(write,"        expectedPacket++;","        expectedPacket++;++absolutePacket;")
    write=replace_once(write,"    ULONG packetIndex = PacketNumber % m_ulNotificationsPerBuffer;","    ULONG packetIndex = static_cast<ULONG>(absolutePacket % m_ulNotificationsPerBuffer);")
    write=replace_once(write,"    return ntStatus;\n}","    if(NT_SUCCESS(ntStatus)&&!m_bCapture&&!m_voxPackets.commit(absolutePacket,m_ulNotificationsPerBuffer))return STATUS_INVALID_DEVICE_STATE;\n    return ntStatus;\n}")
    src=src[:start]+write+src[end:]
    a = src.index("VOID CMiniportWaveRTStream::WriteBytes")
    b = src.index("VOID CMiniportWaveRTStream::ReadBytes", a)
    c = src.index('#pragma code_seg("PAGE")', b)
    write_body = """{
    if(!m_pDmaBuffer||!m_ulDmaBufferSize)return;
    auto adapter=m_pMiniport->GetAdapterCommObj();
    ULONG offset=static_cast<ULONG>(m_ullLinearPosition%m_ulDmaBufferSize);
    if(!VoxFormat(m_pWfExt,true)||m_ulDmaBufferSize%8||offset%8||ByteDisplacement%8||
       ByteDisplacement>m_ulDmaBufferSize||ByteDisplacement>2880u*8u){
        VoxDiscard(adapter,this);RtlZeroMemory(m_pDmaBuffer,m_ulDmaBufferSize);return;
    }
    while(ByteDisplacement){
        ULONG bytes=min(ByteDisplacement,m_ulDmaBufferSize-offset);
        VoxPull(adapter,this,m_pDmaBuffer+offset,bytes);
        offset=(offset+bytes)%m_ulDmaBufferSize;ByteDisplacement-=bytes;
    }
}"""
    read_body = """{
    if(!m_pDmaBuffer||!m_ulDmaBufferSize)return;
    auto adapter=m_pMiniport->GetAdapterCommObj();
    ULONG offset=static_cast<ULONG>(m_ullLinearPosition%m_ulDmaBufferSize);
    if(!VoxFormat(m_pWfExt,false)||m_ulDmaBufferSize%4||offset%4||ByteDisplacement%4||
       ByteDisplacement>m_ulDmaBufferSize||ByteDisplacement>2880u*4u){
        VoxDiscard(adapter,this);m_voxPackets.reset();return;
    }
    if(!m_ulNotificationsPerBuffer||m_ulDmaBufferSize%m_ulNotificationsPerBuffer){
        VoxDiscard(adapter,this);m_voxPackets.reset();return;
    }
    const ULONG packetBytes=m_ulDmaBufferSize/m_ulNotificationsPerBuffer;
    if(!packetBytes||packetBytes%4){VoxDiscard(adapter,this);m_voxPackets.reset();return;}
    auto linear=m_ullLinearPosition;
    while(ByteDisplacement){
        const auto packet=linear/packetBytes;
        const ULONG within=static_cast<ULONG>(linear%packetBytes);
        const ULONG bytes=min(ByteDisplacement,packetBytes-within);
        if(m_voxPackets.ready(packet,m_ulNotificationsPerBuffer))
            VoxPush(adapter,this,m_pDmaBuffer+offset,bytes,&m_voxBlocked);
        else VoxDiscard(adapter,this);
        if(within+bytes==packetBytes)m_voxPackets.consume(packet,m_ulNotificationsPerBuffer);
        linear+=bytes;offset=(offset+bytes)%m_ulDmaBufferSize;ByteDisplacement-=bytes;
    }
}"""
    src = src[:a]+body(src[a:b],write_body)+body(src[b:c],read_body)+src[c:]
    # Conservative permanent block on any nonzero content ID or restriction.
    # This is not DRM compliance certification.
    src = replace_once(src, '    DPF_ENTER(("[CMiniportWaveRT::SetContentId]"));',
        '    DPF_ENTER(("[CMiniportWaveRT::SetContentId]"));\n'
        '    if(!drmRights || contentId || drmRights->CopyProtect || drmRights->DigitalOutputDisable){\n'
        '        InterlockedExchange(&m_voxBlocked,1);VoxStop(this);\n'
        '    }\n'
        '    if(!drmRights)return STATUS_INVALID_PARAMETER;')
    # Final lab-specific state machine: publish RUN/STOP atomically under
    # position lock. Repeated RUN is idempotent, pause invalidates old epochs,
    # and no new DMA movement occurs after a stopped state is published.
    start=src.index("NTSTATUS CMiniportWaveRTStream::SetState")
    end=src.index("\n}",start)+2
    src=src[:start]+body(src[start:end],"""{
    bool cancel=false,arm=false;
    {
        VoxPositionGuard guard(&m_PositionSpinLock);
        if(State_==m_KsState)return STATUS_SUCCESS;
        switch(State_){
        case KSSTATE_RUN:{
            if(!m_pDmaBuffer||!m_ulDmaBufferSize||!m_pNotificationTimer||
                !VoxFormat(m_pWfExt,!!m_bCapture))return STATUS_INVALID_DEVICE_STATE;
            LARGE_INTEGER frequency;
            const auto qpc=KeQueryPerformanceCounter(&frequency);
            voxmic::U64 now=0;
            if(qpc.QuadPart<0||frequency.QuadPart<=0||
               !voxmic::mulDiv(static_cast<voxmic::U64>(qpc.QuadPart),voxmic::hnsPerSecond,
                   static_cast<voxmic::U64>(frequency.QuadPart),now))return STATUS_DEVICE_NOT_READY;
            if(!VoxStart(m_pMiniport->GetAdapterCommObj(),this,!!m_bCapture,&m_voxBlocked))
                return STATUS_DEVICE_BUSY;
            m_ullPerformanceCounterFrequency=frequency;
            m_ullDmaTimeStamp=m_ullLastDPCTimeStamp=now;
            m_hnsElapsedTimeCarryForward=m_hnsDPCTimeCarryForward=m_byteDisplacementCarryForward=0;
            m_KsState=KSSTATE_RUN;
            arm=m_ulNotificationIntervalMs>0;
            break;
        }
        case KSSTATE_STOP:
        case KSSTATE_ACQUIRE:
        case KSSTATE_PAUSE:
            cancel=m_KsState==KSSTATE_RUN||State_==KSSTATE_STOP;
            if(cancel||State_==KSSTATE_STOP){
                VoxStop(this);m_voxPackets.reset();
                if(m_bCapture&&m_pDmaBuffer&&m_ulDmaBufferSize)
                    RtlZeroMemory(m_pDmaBuffer,m_ulDmaBufferSize);
            }
            if(State_==KSSTATE_STOP){
                m_llPacketCounter=0;
                m_ullPlayPosition=m_ullWritePosition=m_ullLinearPosition=m_ullPresentationPosition=0;
                m_ulLastOsReadPacket=m_ulLastOsWritePacket=ULONG_MAX;
                m_ulCurrentWritePosition=0;m_bEoSReceived=FALSE;m_bLastBufferRendered=FALSE;
                m_hnsElapsedTimeCarryForward=m_hnsDPCTimeCarryForward=m_byteDisplacementCarryForward=0;
            }
            m_KsState=State_;break;
        default:return STATUS_INVALID_PARAMETER;
        }
    }
    // PortCls serializes state-control callbacks. Never wait while holding
    // the position lock that the callback needs.
    if(cancel&&m_pNotificationTimer)ExCancelTimer(m_pNotificationTimer,NULL);
    if(arm)ExSetTimer(m_pNotificationTimer,-HNSTIME_PER_MILLISECOND,HNSTIME_PER_MILLISECOND,NULL);
    return STATUS_SUCCESS;
}""")+src[end:]
    # Use checked 64-bit time conversion and bounded DMA access. A valid
    # long stall advances logical position without replaying circular memory.
    start=src.index("VOID CMiniportWaveRTStream::UpdatePosition")
    end=src.index("\n}",start)+2
    src=src[:start]+body(src[start:end],"""{
    if(!m_pDmaBuffer||!m_ulDmaBufferSize||!m_pWfExt)return;
    voxmic::U64 now=0;
    voxmic::DmaAdvance advance;
    if(ilQPC.QuadPart<0||m_ullPerformanceCounterFrequency.QuadPart<=0||
       !voxmic::mulDiv(static_cast<voxmic::U64>(ilQPC.QuadPart),voxmic::hnsPerSecond,
           static_cast<voxmic::U64>(m_ullPerformanceCounterFrequency.QuadPart),now)||
       !voxmic::dmaAdvance(now,m_ullDmaTimeStamp,m_hnsElapsedTimeCarryForward,
           m_pWfExt->Format.nBlockAlign,m_ulDmaBufferSize,m_ullLinearPosition,
           m_ullPresentationPosition,advance)){
        InterlockedExchange(&m_voxBlocked,1);VoxStop(this);m_voxPackets.reset();
        if(m_bCapture)RtlZeroMemory(m_pDmaBuffer,m_ulDmaBufferSize);
        return;
    }
    if(advance.discontinuity||m_bEoSReceived){
        VoxDiscard(m_pMiniport->GetAdapterCommObj(),this);m_voxPackets.reset();
        if(m_bCapture)RtlZeroMemory(m_pDmaBuffer,m_ulDmaBufferSize);
    }else if(advance.bytes){
        const auto bytes=static_cast<ULONG>(advance.bytes);
        if(m_bCapture)WriteBytes(bytes);else ReadBytes(bytes);
    }
    m_ullPlayPosition=m_ullWritePosition=advance.offset;
    m_ullLinearPosition=advance.linear;m_ullPresentationPosition=advance.presentation;
    m_ullDmaTimeStamp=now;m_hnsElapsedTimeCarryForward=advance.carry;
}""")+src[end:]
    # A one-slot render buffer cannot hold the next committed packet
    # without overwriting the currently consumed slot.
    src=replace_once(src,"||!NotificationCount_||!voxmic::dmaRequest",
        "||!NotificationCount_||(!m_bCapture&&NotificationCount_<2)||!voxmic::dmaRequest")
    # Keep producer acceptance aligned with the actual byte position,
    # even when an OS query has advanced it between timer callbacks.
    start=src.index("NTSTATUS CMiniportWaveRTStream::SetWritePacket")
    end=src.index("NTSTATUS CMiniportWaveRTStream::GetOutputStreamPresentationPosition",start)
    write=src[start:end]
    write=replace_once(write,"    LONGLONG currentPacket = m_llPacketCounter;",
        "    if(m_KsState==KSSTATE_RUN)UpdatePosition(KeQueryPerformanceCounter(NULL));\n"
        "    voxmic::U64 completed=0;\n"
        "    if(m_bCapture||!voxmic::completedPackets(m_ullLinearPosition,m_ulDmaBufferSize,m_ulNotificationsPerBuffer,completed))return STATUS_INVALID_DEVICE_STATE;\n"
        "    LONGLONG currentPacket=static_cast<LONGLONG>(completed);")
    write=replace_once(write,"    ULONG packetSize = (m_ulDmaBufferSize / m_ulNotificationsPerBuffer);",
        "    if(m_voxPackets.ready(absolutePacket,m_ulNotificationsPerBuffer))return STATUS_DATA_OVERRUN;\n"
        "    ULONG packetSize = (m_ulDmaBufferSize / m_ulNotificationsPerBuffer);")
    src=src[:start]+write+src[end:]
    start=src.index("NTSTATUS CMiniportWaveRTStream::GetPacketCount")
    end=src.index("\n}",start)+2
    src=src[:start]+body(src[start:end],"""{
    if(!pPacketCount)return STATUS_INVALID_PARAMETER;
    VoxPositionGuard guard(&m_PositionSpinLock);
    if(!m_pDmaBuffer||!m_ulNotificationsPerBuffer)return STATUS_NOT_SUPPORTED;
    if(m_KsState==KSSTATE_RUN)UpdatePosition(KeQueryPerformanceCounter(NULL));
    voxmic::U64 completed=0;
    if(!voxmic::completedPackets(m_ullLinearPosition,m_ulDmaBufferSize,m_ulNotificationsPerBuffer,completed))
        return STATUS_DEVICE_NOT_READY;
    *pPacketCount=LODWORD(completed);
    return STATUS_SUCCESS;
}""")+src[end:]
    # Microsoft's input contract timestamps the first sample, not the
    # last sample. Refresh packet position before reading availability;
    # timer's notification counter remains separate to signal completions.
    start=src.index("NTSTATUS CMiniportWaveRTStream::GetReadPacket")
    end=src.index("NTSTATUS CMiniportWaveRTStream::SetWritePacket",start)
    read=src[start:end]
    read=replace_once(read,"    LONGLONG packetCounter = m_llPacketCounter;",
        "    if(!m_bCapture)return STATUS_INVALID_DEVICE_STATE;\n"
        "    if(m_KsState==KSSTATE_RUN)UpdatePosition(KeQueryPerformanceCounter(NULL));\n"
        "    voxmic::U64 completed=0;\n"
        "    if(!voxmic::completedPackets(m_ullLinearPosition,m_ulDmaBufferSize,m_ulNotificationsPerBuffer,completed))return STATUS_DEVICE_NOT_READY;\n"
        "    LONGLONG packetCounter=static_cast<LONGLONG>(completed);")
    src=src[:start]+read+src[end:]
    # EOS is valid with a zero-length or partial final packet. Clip reads
    # at an absolute terminal byte, but continue nominal packet accounting.
    header=files["minwavertstream.h"]
    header=replace_once(header,"    voxmic::RenderPackets       m_voxPackets;",
        "    voxmic::RenderPackets       m_voxPackets;\n    unsigned long long          m_voxEosEnd;")
    files["minwavertstream.h"]=header
    src=replace_once(src,"    m_voxPackets.reset();\n    m_ulCurrentWritePosition", 
        "    m_voxPackets.reset();m_voxEosEnd=0;\n    m_ulCurrentWritePosition") if "    m_voxPackets.reset();\n    m_ulCurrentWritePosition" in src else replace_once(src,"    m_voxBlocked = 0;\n    m_voxPackets.reset();","    m_voxBlocked = 0;\n    m_voxPackets.reset();m_voxEosEnd=0;")
    src=replace_once(src,"m_ulCurrentWritePosition=0;m_bEoSReceived=FALSE;m_bLastBufferRendered=FALSE;",
        "m_ulCurrentWritePosition=0;m_bEoSReceived=FALSE;m_bLastBufferRendered=FALSE;m_voxEosEnd=0;")
    start=src.index("NTSTATUS CMiniportWaveRTStream::SetWritePacket")
    end=src.index("NTSTATUS CMiniportWaveRTStream::GetOutputStreamPresentationPosition",start)
    write=src[start:end]
    a_eos=write.index("    // Check if EOS flag was passed")
    b_eos=write.index("    if (!NT_SUCCESS(ntStatus))",a_eos)
    write=write[:a_eos]+"""    const DWORD eosFlag=KSSTREAM_HEADER_OPTIONSF_ENDOFSTREAM;
    if(Flags&~eosFlag)return STATUS_INVALID_PARAMETER;
    const bool eos=(Flags&eosFlag)!=0;
    unsigned long long terminal=0;
    if(eos&&!voxmic::eosEnd(absolutePacket,packetSize,EosPacketLength,terminal))return STATUS_INVALID_PARAMETER;
    m_ulLastOsWritePacket=PacketNumber;
    ntStatus=SetCurrentWritePositionInternal(ulCurrentWritePosition);
"""+write[b_eos:]
    write=replace_once(write,"    return ntStatus;\n}","    if(NT_SUCCESS(ntStatus)&&eos){m_voxEosEnd=terminal;m_bEoSReceived=TRUE;}\n    return ntStatus;\n}")
    src=src[:start]+write+src[end:]
    src=replace_once(src,"    if(advance.discontinuity||m_bEoSReceived){","    if(advance.discontinuity){")
    src=replace_once(src,"    if(!_this->m_bEoSReceived){\n        voxmic::U64 completed=0;","    {\n        voxmic::U64 completed=0;")
    src=replace_once(src,"    auto linear=m_ullLinearPosition;\n    while(ByteDisplacement){",
        "    auto linear=m_ullLinearPosition;\n"
        "    if(m_bEoSReceived)ByteDisplacement=voxmic::eosBytes(linear,ByteDisplacement,m_voxEosEnd);\n"
        "    while(ByteDisplacement){")
    files["minwavertstream.cpp"] = src
    return files

def stage(root):
    if git(root, "rev-parse", "HEAD").decode().strip() != REV:
        raise ValueError("wrong upstream checkout")
    files = overlay({name: original(root, name) for name in PINS})
    # All pins and transformation anchors must pass before writing anything.
    for name, content in files.items():
        (root/BASE/name).write_bytes(content.encode("utf-8"))
    local = pathlib.Path(__file__).parent
    for source,target in (("route_buffer.h","vox_route_buffer.h"),("wdk_route.h","vox_wdk_route.h"),("dma_limits.h","vox_dma_limits.h"),("packet_clock.h","vox_packet_clock.h"),("render_packets.h","vox_render_packets.h"),("dma_clock.h","vox_dma_clock.h")):
        data=(local/source).read_bytes()
        if source=="dma_clock.h":
            data=data.replace(b'#include "packet_clock.h"',b'#include "vox_packet_clock.h"')
        (root/BASE/target).write_bytes(data)
    print("VOXMIC_STAGED", REV)

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: stage_wdk.py CHECKOUT")
    stage(pathlib.Path(sys.argv[1]).resolve())

// wincap: stream one window as JPEG frames, also while it is covered.
//   wincap stream <windowID> <maxW> [titleBarPoints]  -> stdout: repeated [u32 length, u32 width, u32 height, JPEG] (big endian)
// With titleBarPoints it also streams H.264 video (15 fps, 2.5 Mbit/s: more than that queues up in the SSM tunnel, up to 1280x720, title bar cut off) in the same pipe:
// those records have the top bit of length set, and width = 1 for a key frame.
import AppKit
import CoreImage
import ScreenCaptureKit
import VideoToolbox

setvbuf(stdout, nil, _IOFBF, 1 << 20)
_ = NSApplication.shared
func die(_ s: String) -> Never { FileHandle.standardError.write((s + "\n").data(using: .utf8)!); exit(1) }

func emit(_ d: Data, _ flag: UInt32, _ w: Int, _ h: Int) {  // callers run on one queue or hold `pipe`
    pipe.lock(); defer { pipe.unlock() }
    var r = [(UInt32(d.count) | flag).bigEndian, UInt32(w).bigEndian, UInt32(h).bigEndian]
    fwrite(&r, 4, 3, stdout); d.withUnsafeBytes { _ = fwrite($0.baseAddress, 1, d.count, stdout) }; if fflush(stdout) != 0 { exit(0) }
}
let pipe = NSLock()

/// Hardware H.264, tuned for delay: no reordering, a key frame every second, Annex B output.
final class Video {
    let w: Int, h: Int, cut: Double; var s: VTCompressionSession!
    init(_ width: Double, _ height: Double, _ cut: Double) {
        self.cut = cut / height
        let k = min(1280 / width, 720 / (height - cut), 1)
        w = Int(width * k) & ~1; h = Int((height - cut) * k) & ~1
        let spec = [kVTVideoEncoderSpecification_EnableLowLatencyRateControl: true] as CFDictionary
        guard VTCompressionSessionCreate(allocator: nil, width: Int32(w), height: Int32(h), codecType: kCMVideoCodecType_H264, encoderSpecification: spec, imageBufferAttributes: [kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA] as CFDictionary, compressedDataAllocator: nil, outputCallback: nil, refcon: nil, compressionSessionOut: &s) == 0 else { die("no H.264 encoder") }
        for (key, v) in [(kVTCompressionPropertyKey_RealTime, true), (kVTCompressionPropertyKey_AllowFrameReordering, false), (kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_High_AutoLevel), (kVTCompressionPropertyKey_AverageBitRate, 2_500_000), (kVTCompressionPropertyKey_MaxKeyFrameInterval, 15), (kVTCompressionPropertyKey_ExpectedFrameRate, 15)] as [(CFString, Any)] { VTSessionSetProperty(s, key: key, value: v as CFTypeRef) }
        VTCompressionSessionPrepareToEncodeFrames(s)
    }
    func push(_ im: CIImage, _ t: CMTime, _ ctx: CIContext, _ cs: CGColorSpace) {
        guard let pool = VTCompressionSessionGetPixelBufferPool(s) else { return }
        var p: CVPixelBuffer?; CVPixelBufferPoolCreatePixelBuffer(nil, pool, &p); guard let p else { return }
        let top = im.extent.height * cut, part = im.cropped(to: CGRect(x: 0, y: 0, width: im.extent.width, height: im.extent.height - top))
        ctx.render(part.transformed(by: CGAffineTransform(scaleX: Double(w) / part.extent.width, y: Double(h) / part.extent.height)), to: p, bounds: CGRect(x: 0, y: 0, width: w, height: h), colorSpace: cs)
        VTCompressionSessionEncodeFrame(s, imageBuffer: p, presentationTimeStamp: t, duration: .invalid, frameProperties: nil, infoFlagsOut: nil) { st, _, b in
            guard st == 0, let b, let data = b.dataBuffer, let f = b.formatDescription else { return }
            let a = (CMSampleBufferGetSampleAttachmentsArray(b, createIfNecessary: false) as? [[CFString: Any]])?.first
            let key = !((a?[kCMSampleAttachmentKey_NotSync] as? Bool) ?? false), mark: [UInt8] = [0, 0, 0, 1]
            var o = Data()
            if key { for i in 0..<2 { var q: UnsafePointer<UInt8>?, n = 0; if CMVideoFormatDescriptionGetH264ParameterSetAtIndex(f, parameterSetIndex: i, parameterSetPointerOut: &q, parameterSetSizeOut: &n, parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil) == 0, let q { o.append(contentsOf: mark); o.append(q, count: n) } } }
            var raw = Data(count: CMBlockBufferGetDataLength(data)); let size = raw.count
            guard raw.withUnsafeMutableBytes({ CMBlockBufferCopyDataBytes(data, atOffset: 0, dataLength: size, destination: $0.baseAddress!) }) == 0 else { return }
            var i = 0
            while i + 4 <= size { let n = raw[i..<i + 4].reduce(0) { $0 << 8 | Int($1) }; guard n > 0, i + 4 + n <= size else { break }; o.append(contentsOf: mark); o.append(raw[(i + 4)..<(i + 4 + n)]); i += 4 + n }
            emit(o, 0x8000_0000, key ? 1 : 0, 0)
        }
    }
}

final class Out: NSObject, SCStreamOutput, SCStreamDelegate {
    let ctx = CIContext(options: [.cacheIntermediates: false]), cs = CGColorSpace(name: CGColorSpace.sRGB)!; var video: Video?, n = 0
    func stream(_ s: SCStream, didOutputSampleBuffer b: CMSampleBuffer, of t: SCStreamOutputType) {
        guard let a = (CMSampleBufferGetSampleAttachmentsArray(b, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]])?.first, let r = a[.status] as? Int, r == SCFrameStatus.complete.rawValue, let px = b.imageBuffer else { return }
        let im = CIImage(cvPixelBuffer: px)
        if let video { video.push(im, b.presentationTimeStamp, ctx, cs); n += 1; if n % 2 != 0 { return } }  // pictures for the dashboard: 7 a second is enough
        guard let j = ctx.jpegRepresentation(of: im, colorSpace: cs, options: [CIImageRepresentationOption(rawValue: kCGImageDestinationLossyCompressionQuality as String): 0.8]) else { return }
        emit(j, 0, Int(im.extent.width), Int(im.extent.height))
    }
    func stream(_ s: SCStream, didStopWithError e: Error) { die("stopped: \(e.localizedDescription)") }
}
let out = Out(); var keep: SCStream?
Task {
    do {
        let c = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: false), a = CommandLine.arguments
        guard a.count > 3, a[1] == "stream", let id = UInt32(a[2]), let maxW = Double(a[3]) else { die("usage: wincap stream <id> <maxWidth>") }
        guard let w = c.windows.first(where: { $0.windowID == id }) else { die("window not found") }
        let g = SCStreamConfiguration(), f = SCContentFilter(desktopIndependentWindow: w), k = min(Double(f.pointPixelScale), maxW / w.frame.width)
        g.width = Int(w.frame.width * k); g.height = Int(w.frame.height * k); g.showsCursor = false; g.ignoreShadowsSingleWindow = true; g.minimumFrameInterval = CMTime(value: 1, timescale: a.count > 4 ? 15 : 20); g.queueDepth = 4
        if a.count > 4, let top = Double(a[4]) { out.video = Video(Double(g.width), Double(g.height), top * k) }
        let s = SCStream(filter: f, configuration: g, delegate: out); try s.addStreamOutput(out, type: .screen, sampleHandlerQueue: DispatchQueue(label: "cap")); try await s.startCapture(); keep = s
    } catch { die("error: \(error.localizedDescription)") }
}
RunLoop.main.run()

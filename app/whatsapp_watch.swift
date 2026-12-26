import Cocoa
import Vision

func fail(_ message: String) -> Never {
    fputs(message + "\n", stderr)
    exit(1)
}

func captureScreen(_ path: String) {
    let task = Process()
    task.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
    task.arguments = ["-x", path]
    do {
        try task.run()
        task.waitUntilExit()
    } catch {
        fail("screencapture failed")
    }
    if task.terminationStatus != 0 {
        fail("screencapture failed")
    }
}

func loadBitmap(_ path: String) -> NSBitmapImageRep {
    guard
        let image = NSImage(contentsOfFile: path),
        let tiff = image.tiffRepresentation,
        let rep = NSBitmapImageRep(data: tiff)
    else { fail("failed to load screenshot") }
    return rep
}

func rgb(_ rep: NSBitmapImageRep, _ x: Int, _ y: Int) -> (Int, Int, Int) {
    guard let data = rep.bitmapData else { return (0, 0, 0) }
    let offset = y * rep.bytesPerRow + x * rep.samplesPerPixel
    // Screenshots load as RGBA.
    return (Int(data[offset]), Int(data[offset + 1]), Int(data[offset + 2]))
}

func isHangupRed(_ r: Int, _ g: Int, _ b: Int) -> Bool {
    return r > 150 && r < 230 && g > 30 && g < 100 && b > 40 && b < 110 && r > g + 70
}

func hangupBox(_ rep: NSBitmapImageRep) -> (Int, Int, Int, Int)? {
    var rowCounts = Array(repeating: 0, count: rep.pixelsHigh)
    var rowMinX = Array(repeating: rep.pixelsWide, count: rep.pixelsHigh)
    var rowMaxX = Array(repeating: 0, count: rep.pixelsHigh)
    let startY = rep.pixelsHigh / 3
    for y in startY..<rep.pixelsHigh {
        for x in stride(from: 0, to: rep.pixelsWide, by: 2) {
            let (r, g, b) = rgb(rep, x, y)
            if isHangupRed(r, g, b) {
                rowCounts[y] += 1
                rowMinX[y] = min(rowMinX[y], x)
                rowMaxX[y] = max(rowMaxX[y], x)
            }
        }
    }

    var bestStart = 0
    var bestEnd = 0
    var bestScore = 0
    var start: Int?
    var score = 0
    for y in 0..<rep.pixelsHigh {
        if rowCounts[y] >= 16 {
            if start == nil { start = y }
            score += rowCounts[y]
        } else if let blockStart = start {
            if score > bestScore {
                bestScore = score
                bestStart = blockStart
                bestEnd = y - 1
            }
            start = nil
            score = 0
        }
    }
    if let blockStart = start, score > bestScore {
        bestScore = score
        bestStart = blockStart
        bestEnd = rep.pixelsHigh - 1
    }
    if bestScore < 180 {
        return nil
    }

    var minX = rep.pixelsWide
    var maxX = 0
    for y in bestStart...bestEnd {
        minX = min(minX, rowMinX[y])
        maxX = max(maxX, rowMaxX[y])
    }
    let width = maxX - minX
    let height = bestEnd - bestStart
    if width < 70 || width > 200 || height < 24 || height > 100 {
        return nil
    }
    return (minX, bestStart, maxX, bestEnd)
}

func cropStatus(_ rep: NSBitmapImageRep, box: (Int, Int, Int, Int)) -> CGImage? {
    let (minX, minY, _, maxY) = box
    // colorAt y matches the bitmap row used by these screenshots.
    let left = max(0, minX - 760)
    let top = max(0, minY - 180)
    let width = min(rep.pixelsWide - left, 980)
    let height = min(rep.pixelsHigh - top, maxY - top + 40)
    guard width > 40, height > 40, let cg = rep.cgImage else { return nil }
    // CGImage cropping origin is top-left.
    let rect = CGRect(x: left, y: top, width: width, height: height)
    return cg.cropping(to: rect)
}

func ocrText(_ image: CGImage) -> String {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .fast
    request.usesLanguageCorrection = false
    let handler = VNImageRequestHandler(cgImage: image, options: [:])
    do {
        try handler.perform([request])
    } catch {
        return ""
    }
    let parts = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
    return parts.joined(separator: " ")
}

func classify(_ text: String) -> String {
    let lowered = text.lowercased()
    if lowered.contains("calling") || lowered.contains("ringing") {
        return "ringing"
    }
    if lowered.contains("in call") {
        return "connected"
    }
    let timer = try? NSRegularExpression(pattern: #"\b\d{1,2}:\d{2}\b"#)
    let range = NSRange(text.startIndex..<text.endIndex, in: text)
    if timer?.firstMatch(in: text, range: range) != nil {
        return "connected"
    }
    return "idle"
}

let args = CommandLine.arguments
guard args.count >= 2 else { fail("usage: whatsapp_watch state|classify TEXT") }
switch args[1] {
case "classify":
    guard args.count >= 3 else { fail("usage: whatsapp_watch classify TEXT") }
    print(classify(args[2...].joined(separator: " ")))
case "state", "state-image":
    let shot: String
    if args[1] == "state-image" {
        guard args.count >= 3 else { fail("usage: whatsapp_watch state-image PATH") }
        shot = args[2]
    } else {
        shot = "/tmp/gotchu-whatsapp-watch.png"
        captureScreen(shot)
    }
    let rep = loadBitmap(shot)
    guard let box = hangupBox(rep), let crop = cropStatus(rep, box: box) else {
        print("idle")
        break
    }
    print(classify(ocrText(crop)))
    if CommandLine.arguments.contains("--debug") {
        fputs("box \(box) text \(ocrText(crop))\n", stderr)
    }
default:
    fail("usage: whatsapp_watch state|classify TEXT")
}

import Cocoa
import Vision

func fail(_ message: String) -> Never {
    fputs(message + "\n", stderr)
    exit(1)
}

func screenInfo() {
    guard let screen = NSScreen.main else { fail("no main screen") }
    let frame = screen.frame
    print("\(Int(frame.width)) \(Int(frame.height)) \(screen.backingScaleFactor)")
}

func click(x: Double, y: Double) {
    let point = CGPoint(x: x, y: y)
    guard
        let down = CGEvent(
            mouseEventSource: nil,
            mouseType: .leftMouseDown,
            mouseCursorPosition: point,
            mouseButton: .left
        ),
        let up = CGEvent(
            mouseEventSource: nil,
            mouseType: .leftMouseUp,
            mouseCursorPosition: point,
            mouseButton: .left
        )
    else { fail("click event failed") }
    down.post(tap: .cghidEventTap)
    up.post(tap: .cghidEventTap)
}

func ocr(path: String) {
    guard
        let image = NSImage(contentsOfFile: path),
        let tiff = image.tiffRepresentation,
        let rep = NSBitmapImageRep(data: tiff),
        let cgImage = rep.cgImage
    else { fail("failed to load image") }

    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
    do {
        try handler.perform([request])
    } catch {
        fail("ocr failed")
    }

    let observations = request.results ?? []
    print("size \(cgImage.width)x\(cgImage.height)")
    for observation in observations {
        guard let text = observation.topCandidates(1).first?.string else { continue }
        let box = observation.boundingBox
        let x = box.origin.x * CGFloat(cgImage.width)
        let y = (1.0 - box.origin.y - box.size.height) * CGFloat(cgImage.height)
        let w = box.size.width * CGFloat(cgImage.width)
        let h = box.size.height * CGFloat(cgImage.height)
        print(String(format: "%.1f,%.1f %.1fx%.1f %@", x, y, w, h, text))
    }
}

let args = CommandLine.arguments
guard args.count >= 2 else { fail("usage: call_banner screen|ocr|click") }
switch args[1] {
case "screen":
    screenInfo()
case "ocr":
    guard args.count >= 3 else { fail("usage: call_banner ocr image.png") }
    ocr(path: args[2])
case "click":
    guard args.count >= 4, let x = Double(args[2]), let y = Double(args[3]) else {
        fail("usage: call_banner click x y")
    }
    click(x: x, y: y)
default:
    fail("usage: call_banner screen|ocr|click")
}

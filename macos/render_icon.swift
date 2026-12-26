import AppKit

let side = 1024
let image = NSImage(size: NSSize(width: side, height: side))
image.lockFocus()
guard let ctx = NSGraphicsContext.current?.cgContext else {
    fputs("Could not draw the Gotchu icon.\n", stderr)
    exit(1)
}
ctx.setFillColor(NSColor.clear.cgColor)
ctx.fill(CGRect(x: 0, y: 0, width: side, height: side))

func rounded(_ rect: CGRect, _ radius: CGFloat, _ color: NSColor) {
    ctx.setFillColor(color.cgColor)
    let path = CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)
    ctx.addPath(path)
    ctx.fillPath()
}

let scale = CGFloat(side) / 512
ctx.saveGState()
ctx.translateBy(x: 0, y: CGFloat(side))
ctx.scaleBy(x: scale, y: -scale)

rounded(CGRect(x: 50, y: 50, width: 412, height: 412), 94, NSColor(calibratedRed: 0.110, green: 0.141, blue: 0.133, alpha: 1))
rounded(CGRect(x: 82, y: 82, width: 348, height: 348), 66, NSColor(calibratedRed: 0.059, green: 0.082, blue: 0.075, alpha: 1))

ctx.setFillColor(NSColor(calibratedRed: 0.169, green: 0.212, blue: 0.196, alpha: 1).cgColor)
let face = CGMutablePath()
face.move(to: CGPoint(x: 94, y: 148))
face.addArc(tangent1End: CGPoint(x: 94, y: 94), tangent2End: CGPoint(x: 148, y: 94), radius: 54)
face.addLine(to: CGPoint(x: 364, y: 94))
face.addArc(tangent1End: CGPoint(x: 418, y: 94), tangent2End: CGPoint(x: 418, y: 148), radius: 54)
face.addLine(to: CGPoint(x: 418, y: 260))
face.addLine(to: CGPoint(x: 94, y: 260))
face.closeSubpath()
ctx.addPath(face)
ctx.fillPath()

ctx.setFillColor(NSColor(calibratedRed: 0.243, green: 0.878, blue: 0.498, alpha: 1).cgColor)
ctx.fillEllipse(in: CGRect(x: 157, y: 153, width: 62, height: 62))
rounded(CGRect(x: 286, y: 171, width: 76, height: 26), 13, NSColor(calibratedRed: 0.243, green: 0.878, blue: 0.498, alpha: 1))

ctx.setFillColor(NSColor(calibratedRed: 0.725, green: 0.753, blue: 0.737, alpha: 1).cgColor)
let chin = CGMutablePath()
chin.move(to: CGPoint(x: 94, y: 256))
chin.addQuadCurve(to: CGPoint(x: 418, y: 256), control: CGPoint(x: 256, y: 318))
chin.addLine(to: CGPoint(x: 418, y: 364))
chin.addArc(tangent1End: CGPoint(x: 418, y: 418), tangent2End: CGPoint(x: 364, y: 418), radius: 54)
chin.addLine(to: CGPoint(x: 148, y: 418))
chin.addArc(tangent1End: CGPoint(x: 94, y: 418), tangent2End: CGPoint(x: 94, y: 364), radius: 54)
chin.closeSubpath()
ctx.addPath(chin)
ctx.fillPath()

ctx.setFillColor(NSColor(calibratedRed: 0.957, green: 0.969, blue: 0.961, alpha: 1).cgColor)
let smile = CGMutablePath()
smile.move(to: CGPoint(x: 94, y: 256))
smile.addQuadCurve(to: CGPoint(x: 418, y: 256), control: CGPoint(x: 256, y: 318))
smile.addLine(to: CGPoint(x: 418, y: 350))
smile.addArc(tangent1End: CGPoint(x: 418, y: 404), tangent2End: CGPoint(x: 364, y: 404), radius: 54)
smile.addLine(to: CGPoint(x: 148, y: 404))
smile.addArc(tangent1End: CGPoint(x: 94, y: 404), tangent2End: CGPoint(x: 94, y: 350), radius: 54)
smile.closeSubpath()
ctx.addPath(smile)
ctx.fillPath()
ctx.restoreGState()
image.unlockFocus()

guard let tiff = image.tiffRepresentation,
      let rep = NSBitmapImageRep(data: tiff),
      let png = rep.representation(using: .png, properties: [:]) else {
    fputs("Could not encode the Gotchu icon.\n", stderr)
    exit(1)
}
let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "GotchuIcon.png"
try png.write(to: URL(fileURLWithPath: out))

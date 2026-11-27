import AppKit

let directory = URL(fileURLWithPath: CommandLine.arguments[1])
for points in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = points * scale
        let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
            bytesPerRow: 0, bitsPerPixel: 0)!
        let graphics = NSGraphicsContext(bitmapImageRep: bitmap)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = graphics
        let context = graphics.cgContext
        context.scaleBy(x: CGFloat(pixels) / 128, y: CGFloat(pixels) / 128)
        context.setFillColor(red: 0.08, green: 0.25, blue: 0.21, alpha: 1)
        context.addPath(CGPath(roundedRect: CGRect(x: 6, y: 6, width: 116, height: 116),
            cornerWidth: 26, cornerHeight: 26, transform: nil))
        context.fillPath()
        context.setStrokeColor(red: 0.7, green: 0.92, blue: 0.75, alpha: 1)
        context.setLineWidth(6)
        context.setLineCap(.round)
        for (index, height) in [15, 34, 58, 43, 25, 12].enumerated() {
            let x = CGFloat(34 + index * 12)
            let half = CGFloat(height) / 2
            context.move(to: CGPoint(x: x, y: 64 - half))
            context.addLine(to: CGPoint(x: x, y: 64 + half))
            context.strokePath()
        }
        NSGraphicsContext.restoreGraphicsState()
        let suffix = scale == 2 ? "@2x" : ""
        let target = directory.appendingPathComponent("icon_\(points)x\(points)\(suffix).png")
        try bitmap.representation(using: .png, properties: [:])!.write(to: target)
    }
}

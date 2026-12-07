// swift-tools-version:5.9
import PackageDescription

// RiveloKit is deliberately dependency-free and imports neither ARKit nor UIKit:
// the numerics are the part that must be verifiable off-device and comparable,
// number for number, against the Python package in the repository root.
let package = Package(
    name: "RiveloKit",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [
        .library(name: "RiveloKit", targets: ["RiveloKit"]),
    ],
    targets: [
        .target(name: "RiveloKit"),
        .testTarget(
            name: "RiveloKitTests",
            dependencies: ["RiveloKit"],
            resources: [.copy("Fixtures")]
        ),
    ]
)

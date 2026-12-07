//  MapSectionTests.swift
//  A cross-section picked on a map: placed by GPS and the compass, lined up on
//  the camera, undone, forgotten with the world frame, and recorded with its
//  latitudes and longitudes.
//
//  GPS and the compass are stood in for by a `GeoFix` that is wrong by a known
//  shift and turn, so lining up has a known answer: the truth.  The geometry
//  itself is RiveloKit's and is tested there; this is the survey's bookkeeping.

import PDFKit
import RiveloKit
import UIKit
import XCTest
@testable import Rivelo

final class MapSectionTests: XCTestCase {
    private let lowRes = PinholeIntrinsics(horizontalFovDegrees: 60, width: 640, height: 480)

    /// The phone 3 m above the water at the world origin, aimed 25 degrees
    /// down along -Z.
    private func aimed() -> CameraSnapshot {
        CameraSnapshot(intrinsics: lowRes, pose: .looking(fromHeight: 3, downDegrees: 25))
    }

    /// Where the map really lies: its origin at the phone, north along -Z.
    private func truth() throws -> GeoRegistration {
        try GeoRegistration(origin: GeoPoint(latitude: 54.7753, longitude: -1.5849),
                            originWorld: PlanePoint(x: 0, z: 0), north: PlaneVector(x: 0, z: -1))
    }

    /// A 6 m section 8 m out, as picked on the map.
    private func picks() throws -> MapPicks {
        let t = try truth()
        return MapPicks(start: t.geo(PlanePoint(x: -3, z: -8)), end: t.geo(PlanePoint(x: 3, z: -8)))
    }

    /// What GPS and the compass make of it: 6 degrees and a metre out.
    private func fix() throws -> GeoFix {
        GeoFix(registration: try truth().rotated(by: 6 * .pi / 180, about: PlanePoint(x: 0, z: 0))
                   .translated(by: PlaneVector(x: 1, z: 0.5)),
               gpsAccuracyM: 3, headingSigmaDegrees: 5)
    }

    private func measured() -> SurveyModel {
        let model = SurveyModel()
        model.survey.section.stationCount = 5
        model.survey.sti.searchLineLengthM = 4
        model.survey.capture.framesPerSecond = 30
        model.survey.capture.durationSeconds = 5
        model.adopt(WaterPlane(y: 0, fitResidualM: 0.02, sampleCount: 80,
                               measuredOnWaterSurface: false))
        return model
    }

    private func assertSame(_ a: PlanePoint?, _ b: PlanePoint, accuracy: Double = 1e-6,
                            _ message: String = "", line: UInt = #line) {
        guard let a else { return XCTFail("no point: \(message)", line: line) }
        XCTAssertEqual(a.x, b.x, accuracy: accuracy, message, line: line)
        XCTAssertEqual(a.z, b.z, accuracy: accuracy, message, line: line)
    }

    // MARK: - placing and lining up

    /// The map gives both ends at once, where GPS and the compass put them;
    /// the downstream point is next, and the layout waits for it, since the
    /// phone has been held to look at the map rather than at the river.
    func testAMapSectionIsPlacedWhereGPSAndTheCompassPutIt() throws {
        let model = measured()
        let f = try fix()
        let p = try picks()
        XCTAssertTrue(model.useMapSection(p, fix: f))

        assertSame(model.sectionStart, f.registration.world(p.start))
        assertSame(model.sectionEnd, f.registration.world(p.end))
        XCTAssertEqual(model.sectionWidthM ?? 0, 6, accuracy: 1e-6, "the map's length")
        XCTAssertEqual(model.pickTarget, .downstream)
        XCTAssertNil(model.layout, "built from the next aimed tap, not from the map's pose")
        XCTAssertEqual(model.mapPicks, p)

        let far: Double = (73.0).squareRoot() * 5 * .pi / 180
        XCTAssertEqual(model.mapSection?.remainingUncertaintyM ?? 0, (9 + far * far).squareRoot(), accuracy: 1e-6)

        model.handleTap(world: PlanePoint(x: 0, z: -20), seenFrom: aimed())
        XCTAssertEqual(model.pickTarget, .waterOutline)
        XCTAssertEqual(model.layout?.searchLines.count, 5)
        XCTAssertEqual(model.layout?.widthM ?? 0, 6, accuracy: 1e-6)
    }

    func testWithNoWaterLevelTheMapSectionIsRefused() throws {
        let model = SurveyModel()
        XCTAssertFalse(model.useMapSection(try picks(), fix: try fix()))
        XCTAssertNil(model.mapSection)
        XCTAssertEqual(model.tapHint, "Measure the water level first.")
    }

    /// Pinning the near end takes the GPS error out, and sighting the far end
    /// the compass's: with both, the section is where it really is, whatever
    /// GPS and the compass said -- and the far end needs only a bearing.
    func testLiningUpBothEndsPutsTheSectionWhereItReallyIs() throws {
        let model = measured()
        let t = try truth()
        model.useMapSection(try picks(), fix: try fix())
        model.handleTap(world: PlanePoint(x: 0, z: -20), seenFrom: aimed())

        model.beginLiningUp(near: true)
        XCTAssertEqual(model.pickTarget, .alignStart)
        model.handleTap(world: PlanePoint(x: -3, z: -8), seenFrom: aimed())
        assertSame(model.sectionStart, PlanePoint(x: -3, z: -8))
        XCTAssertEqual(model.pickTarget, .waterOutline, "back to what was being tapped for")
        XCTAssertNotNil(model.mapSection?.startPin)
        XCTAssertEqual(model.sectionWidthM ?? 0, 6, accuracy: 1e-6)

        model.beginLiningUp(near: false)
        XCTAssertEqual(model.pickTarget, .alignEnd)
        // Tapped well short of the far end, on the same bearing.
        model.handleTap(world: PlanePoint(x: 1.2, z: -3.2), seenFrom: aimed())
        assertSame(model.sectionEnd, PlanePoint(x: 3, z: -8))
        assertSame(model.sectionStart, PlanePoint(x: -3, z: -8))
        XCTAssertNil(model.mapSection?.remainingUncertaintyM, "nothing left of GPS or the compass")
        XCTAssertEqual(model.mapSection?.placement.turnDegrees ?? 0, -6, accuracy: 1e-6)

        // The registration the exports use agrees with the truth everywhere.
        let elsewhere = PlanePoint(x: 14, z: -31)
        let placed = try XCTUnwrap(model.mapSection?.placement.registration)
        assertSame(placed.world(t.geo(elsewhere)), elsewhere)
        XCTAssertEqual(model.layout?.searchLines.count, 5, "the layout follows the section")
    }

    /// The screen sights along the tap's ray, which need not meet the water.
    func testTheFarEndCanBeSightedAlongARayAlone() throws {
        let model = measured()
        model.useMapSection(try picks(), fix: try fix())
        model.beginLiningUp(near: false)
        model.sightMapSectionEnd(Sighting(from: PlanePoint(x: 0, z: 0),
                                          direction: PlaneVector(x: 3, z: -8)),
                                 seenFrom: aimed())
        // Turned about the phone, which is where the GPS fix put the map's
        // origin -- so the metre of GPS error is still there.
        let end = try XCTUnwrap(model.sectionEnd)
        XCTAssertEqual(atan2(end.z, end.x), atan2(-8, 3), accuracy: 1e-9, "on the bearing")
        XCTAssertEqual(model.mapSection?.remainingUncertaintyM, 3, "the GPS error is left")
        XCTAssertEqual(model.pickTarget, .downstream)
        XCTAssertNotNil(model.layout, "built from the view the sighting was taken in")
    }

    func testALineUpCanBeCancelledOrReset() throws {
        let model = measured()
        model.useMapSection(try picks(), fix: try fix())
        let placed = model.sectionStart

        model.beginLiningUp(near: true)
        model.undoLastTap()
        XCTAssertEqual(model.pickTarget, .downstream, "cancelled")
        XCTAssertEqual(model.sectionStart, placed, "and nothing moved")
        XCTAssertNotNil(model.mapSection)

        model.beginLiningUp(near: true)
        model.handleTap(world: PlanePoint(x: -3, z: -8), seenFrom: aimed())
        XCTAssertNotEqual(model.sectionStart, placed)
        model.resetLiningUp()
        XCTAssertEqual(model.sectionStart, placed, "back where GPS and the compass put it")
        XCTAssertNil(model.mapSection?.startPin)
    }

    /// A sighting no section of the map's length could reach, from the
    /// pinned near end, is not used, and says why.
    func testAnImpossibleSightingIsRefusedWithAReason() throws {
        let model = measured()
        model.useMapSection(try picks(), fix: try fix())
        model.beginLiningUp(near: true)
        model.handleTap(world: PlanePoint(x: -3, z: -8), seenFrom: aimed())
        let before = model.sectionEnd

        model.beginLiningUp(near: false)
        model.sightMapSectionEnd(Sighting(from: PlanePoint(x: 0, z: 0),
                                          direction: PlaneVector(x: 1, z: 0)))
        XCTAssertEqual(model.sectionEnd, before)
        XCTAssertEqual(model.pickTarget, .alignEnd, "still lining up, to try again")
        XCTAssertTrue(model.tapHint?.contains("cannot reach") ?? false, model.tapHint ?? "no hint")
    }

    // MARK: - undo and forgetting

    func testOneUndoTakesTheWholeMapSection() throws {
        let model = measured()
        model.useMapSection(try picks(), fix: try fix())
        model.undoLastTap()
        XCTAssertNil(model.sectionStart)
        XCTAssertNil(model.sectionEnd)
        XCTAssertNil(model.mapSection)
        XCTAssertEqual(model.pickTarget, .sectionStart, "free to tap on the camera instead")
        XCTAssertNotNil(model.mapPicks, "the map still has them")
    }

    /// The world frame goes when the water level is measured again; the
    /// picks are on the Earth, so the map keeps them.
    func testRemeasuringForgetsThePlacementButNotThePicks() throws {
        let model = measured()
        let p = try picks()
        model.useMapSection(p, fix: try fix())
        model.remeasureWaterLevel()
        XCTAssertNil(model.mapSection)
        XCTAssertNil(model.sectionStart)
        XCTAssertEqual(model.mapPicks, p)
        UIApplication.shared.isIdleTimerDisabled = false
    }

    /// A map section replaces a tapped one, and everything that followed from it.
    func testAMapSectionReplacesATappedOne() throws {
        let model = measured()
        for w in [PlanePoint(x: -2, z: -6), PlanePoint(x: 4, z: -9), PlanePoint(x: 1, z: -15)] {
            model.handleTap(world: w, seenFrom: aimed())
        }
        XCTAssertEqual(model.pickTarget, .waterOutline)
        model.useMapSection(try picks(), fix: try fix())
        XCTAssertNil(model.downstream)
        XCTAssertTrue(model.waterPolygon.isEmpty)
        XCTAssertEqual(model.pickTarget, .downstream)
        XCTAssertEqual(model.sectionWidthM ?? 0, 6, accuracy: 1e-6)
    }

    // MARK: - recording

    /// What Documents held before the test; only what appears during it is
    /// removed afterwards, since on a phone the folder holds real measurements.
    private var documentsBefore: Set<String> = []

    private func documents() -> [String] {
        (try? FileManager.default.contentsOfDirectory(atPath: URL.documentsDirectory.path)) ?? []
    }

    override func setUp() {
        super.setUp()
        documentsBefore = Set(documents())
    }

    override func tearDown() {
        for name in documents() where !documentsBefore.contains(name) {
            try? FileManager.default.removeItem(at: URL.documentsDirectory.appendingPathComponent(name))
        }
        UIApplication.shared.isIdleTimerDisabled = false
        super.tearDown()
    }

    /// A recording made on a section from the map is saved with where it is on
    /// the Earth: the section in `summary.json`, a latitude and longitude for
    /// every station there and in `velocity.csv`, and a line in the report.
    func testARecordingFromTheMapIsSavedWithItsLatitudesAndLongitudes() throws {
        let model = measured()
        model.useMapSection(try picks(), fix: try fix())
        model.handleTap(world: PlanePoint(x: 0, z: -20), seenFrom: aimed())
        model.beginLiningUp(near: true)
        model.handleTap(world: PlanePoint(x: -3, z: -8), seenFrom: aimed())

        model.go(to: .record)
        model.startRecording(from: aimed())
        XCTAssertNil(model.recordingError)
        let width = try XCTUnwrap(model.layout).searchLines.reduce(0) { $0 + $1.sampleCount }
        var noise = DeterministicNoise(seed: 4)
        model.capture.syncOnFrameQueue {
            for k in 0..<150 {
                let row = (0..<width).map { _ in Float(128 + 60 * noise.next()) }
                model.capture.recordRow(row, timestamp: Double(k) / 30)
            }
        }
        model.stopRecordingAndAnalyse()
        let done = expectation(for: NSPredicate { _, _ in model.result != nil }, evaluatedWith: nil)
        wait(for: [done], timeout: 20)

        let folder = try XCTUnwrap(model.exportDirectory)
        let registration = try XCTUnwrap(model.mapSection?.placement.registration)

        let summary = try XCTUnwrap(JSONSerialization.jsonObject(
            with: Data(contentsOf: folder.appendingPathComponent("summary.json"))) as? [String: Any])
        let geo = try XCTUnwrap(summary["section_geo"] as? [String: Any])
        XCTAssertEqual(geo["near_end_pinned"] as? Bool, true)
        XCTAssertEqual(geo["far_end_sighted"] as? Bool, false)
        let stations = try XCTUnwrap(summary["stations"] as? [[String: Any]])
        XCTAssertEqual(stations.count, 5)
        for station in stations {
            let onMap = GeoPoint(latitude: try XCTUnwrap(station["latitude"] as? Double),
                                 longitude: try XCTUnwrap(station["longitude"] as? Double))
            let world = registration.world(onMap)
            XCTAssertEqual(world.x, try XCTUnwrap(station["x_world_m"] as? Double), accuracy: 1e-3)
            XCTAssertEqual(world.z, try XCTUnwrap(station["z_world_m"] as? Double), accuracy: 1e-3)
        }

        let csv = try String(contentsOf: folder.appendingPathComponent("velocity.csv"), encoding: .utf8)
        let rows = csv.split(separator: "\n").map { $0.split(separator: ",", omittingEmptySubsequences: false) }
        XCTAssertEqual(rows[0].suffix(2), ["latitude", "longitude"])
        for row in rows.dropFirst() {
            XCTAssertNotNil(Double(row[row.count - 2]), "latitude filled")
            XCTAssertNotNil(Double(row[row.count - 1]), "longitude filled")
        }

        let report = try XCTUnwrap(PDFDocument(url: folder.appendingPathComponent("report.pdf")))
        // Words, whatever line breaks the layout put between them.
        let words = (report.string ?? "").components(separatedBy: .whitespacesAndNewlines)
            .filter { !$0.isEmpty }.joined(separator: " ")
        XCTAssertTrue(words.contains("picked on a map and placed by the near end pinned"), words)
    }
}

//  GeoReferenceTests.swift
//  A cross-section picked on a map: the ellipsoid, the registration into the
//  world frame, north from the compass, and lining the map up on the camera.

import XCTest
@testable import RiveloKit

final class TangentPlaneTests: XCTestCase {
    /// The length of a degree of latitude and of longitude on WGS84, from the
    /// standard table (to the metre).  A sphere of any radius gets the
    /// equator or the pole wrong by over half a kilometre per degree.
    func testDegreeLengthsMatchTheWGS84Table() {
        let table: [(latitude: Double, north: Double, east: Double)] = [
            (0, 110_574, 111_320), (15, 110_649, 107_551), (30, 110_852, 96_486),
            (45, 111_133, 78_847), (60, 111_412, 55_800), (75, 111_618, 28_902),
        ]
        for row in table {
            let plane = LocalTangentPlane(origin: GeoPoint(latitude: row.latitude, longitude: 10))
            // Half a degree each way, so the arc is centred where the table's is.
            let north = plane.offset(of: GeoPoint(latitude: row.latitude + 0.5, longitude: 10)).north
                - plane.offset(of: GeoPoint(latitude: row.latitude - 0.5, longitude: 10)).north
            let east = plane.offset(of: GeoPoint(latitude: row.latitude, longitude: 10.5)).east
                - plane.offset(of: GeoPoint(latitude: row.latitude, longitude: 9.5)).east
            XCTAssertEqual(north, row.north, accuracy: 1.5, "a degree of latitude at \(row.latitude)")
            XCTAssertEqual(east, row.east, accuracy: 1.5, "a degree of longitude at \(row.latitude)")
        }
    }

    func testOffsetAndPointAreInverses() {
        let origins = [GeoPoint(latitude: 54.7753, longitude: -1.5849),   // a river in Durham
                       GeoPoint(latitude: -33.86, longitude: 151.21),
                       GeoPoint(latitude: 0.001, longitude: 179.9995)]    // by the antimeridian
        for origin in origins {
            let plane = LocalTangentPlane(origin: origin)
            for (e, n) in [(0.0, 0.0), (85.0, -12.0), (-430.0, 920.0), (1500.0, 1500.0)] {
                let p = plane.point(east: e, north: n)
                XCTAssertTrue(p.isValid, "\(p)")
                let back = plane.offset(of: p)
                XCTAssertEqual(back.east, e, accuracy: 1e-6)
                XCTAssertEqual(back.north, n, accuracy: 1e-6)
            }
        }
    }

    /// Across the antimeridian the short way round is a few metres, not the
    /// width of the Earth.
    func testTheAntimeridianIsCrossedTheShortWay() {
        let plane = LocalTangentPlane(origin: GeoPoint(latitude: 0, longitude: 179.9999))
        let east = plane.offset(of: GeoPoint(latitude: 0, longitude: -179.9999)).east
        XCTAssertEqual(east, 0.0002 * 111_319.5, accuracy: 0.01)
    }
}

final class GeoRegistrationTests: XCTestCase {
    private let origin = GeoPoint(latitude: 54.7753, longitude: -1.5849)

    /// With north along world -Z the frame is ARKit's own `.gravityAndHeading`
    /// frame: east along +X.
    func testNorthAlongMinusZPutsEastAlongPlusX() throws {
        let r = try GeoRegistration(origin: origin, originWorld: PlanePoint(x: 2, z: 3),
                                    north: PlaneVector(x: 0, z: -1))
        let plane = r.plane
        let tenNorth = r.world(plane.point(east: 0, north: 10))
        let tenEast = r.world(plane.point(east: 10, north: 0))
        XCTAssertEqual(tenNorth.x, 2, accuracy: 1e-6)
        XCTAssertEqual(tenNorth.z, -7, accuracy: 1e-6)
        XCTAssertEqual(tenEast.x, 12, accuracy: 1e-6)
        XCTAssertEqual(tenEast.z, 3, accuracy: 1e-6)
        XCTAssertEqual(r.bearingOfWorldMinusZDegrees, 0, accuracy: 1e-9)
    }

    /// World -Z faces east when north is along world -X.
    func testTheBearingOfWorldMinusZ() throws {
        let r = try GeoRegistration(origin: origin, originWorld: PlanePoint(x: 0, z: 0),
                                    north: PlaneVector(x: -1, z: 0))
        XCTAssertEqual(r.bearingOfWorldMinusZDegrees, 90, accuracy: 1e-9)
        let tenEast = r.world(r.plane.point(east: 10, north: 0))
        XCTAssertEqual(tenEast.x, 0, accuracy: 1e-6)
        XCTAssertEqual(tenEast.z, -10, accuracy: 1e-6)
    }

    func testWorldAndGeoAreInverses() throws {
        let r = try GeoRegistration(origin: origin, originWorld: PlanePoint(x: -4, z: 1.5),
                                    north: PlaneVector(x: 0.3, z: -0.8))
        for w in [PlanePoint(x: 0, z: 0), PlanePoint(x: 37, z: -61), PlanePoint(x: -120, z: 8)] {
            let back = r.world(r.geo(w))
            XCTAssertEqual(back.x, w.x, accuracy: 1e-6)
            XCTAssertEqual(back.z, w.z, accuracy: 1e-6)
        }
    }

    func testTurningAboutAPivotIsRigidAndKeepsThePivot() throws {
        let r = try GeoRegistration(origin: origin, originWorld: PlanePoint(x: 1, z: 2),
                                    north: PlaneVector(x: 0, z: -1))
        let a = r.plane.point(east: 20, north: 35)
        let b = r.plane.point(east: -15, north: 70)
        let pivot = PlanePoint(x: 5, z: -9)
        let turned = r.rotated(by: 0.4, about: pivot)
        XCTAssertEqual(distance(turned.world(a), turned.world(b)),
                       distance(r.world(a), r.world(b)), accuracy: 1e-9)
        XCTAssertEqual(distance(turned.world(a), pivot), distance(r.world(a), pivot), accuracy: 1e-9)
        XCTAssertEqual((turned.world(a) - pivot).angle - (r.world(a) - pivot).angle, 0.4,
                       accuracy: 1e-9)
        XCTAssertEqual(turned.north.angle - r.north.angle, 0.4, accuracy: 1e-12)
    }

    func testAnInvalidOriginIsRefused() {
        XCTAssertThrowsError(try GeoRegistration(origin: GeoPoint(latitude: 91, longitude: 0),
                                                 originWorld: PlanePoint(x: 0, z: 0),
                                                 north: PlaneVector(x: 0, z: -1)))
        XCTAssertThrowsError(try GeoRegistration(origin: origin, originWorld: PlanePoint(x: 0, z: 0),
                                                 north: PlaneVector(x: 0, z: 0)))
    }
}

// MARK: - the compass

/// A camera pose with the given yaw, pitch and roll, degrees: `R = Ry Rx Rz`.
private func attitude(yaw: Double, pitch: Double, roll: Double,
                  at p: (x: Double, y: Double, z: Double) = (0, 1.5, 0)) -> CameraPose {
    let (y, x, z) = (yaw * .pi / 180, pitch * .pi / 180, roll * .pi / 180)
    let ry = [[cos(y), 0, sin(y)], [0, 1, 0], [-sin(y), 0, cos(y)]]
    let rx = [[1, 0, 0], [0, cos(x), -sin(x)], [0, sin(x), cos(x)]]
    let rz = [[cos(z), -sin(z), 0], [sin(z), cos(z), 0], [0, 0, 1]]
    func mul(_ a: [[Double]], _ b: [[Double]]) -> [[Double]] {
        (0..<3).map { i in (0..<3).map { j in (0..<3).reduce(0) { $0 + a[i][$1] * b[$1][j] } } }
    }
    let r = mul(mul(ry, rx), rz)
    var m = [Double](repeating: 0, count: 16)
    for col in 0..<3 { for row in 0..<3 { m[4 * col + row] = r[row][col] } }
    m[12] = p.x; m[13] = p.y; m[14] = p.z; m[15] = 1
    return CameraPose(columnMajor: m)
}

/// A world vector as the phone's motion sensors would report it: in the
/// phone's own axes.
private func inDevice(_ v: (x: Double, y: Double, z: Double), pose: CameraPose) -> Vector3 {
    let origin = pose.position
    let camera = pose.toCamera((origin.x + v.x, origin.y + v.y, origin.z + v.z))
    return deviceAxes(fromCamera: camera)
}

final class CompassTests: XCTestCase {
    func testDeviceAndCameraAxesAreInverses() {
        let v = Vector3(x: 0.3, y: -1.2, z: 2.5)
        XCTAssertEqual(deviceAxes(fromCamera: cameraAxes(fromDevice: v)), v)
        // The phone's top, +Y, is the camera's -X: ARKit's +X runs from the
        // front camera towards the Home button.
        let top = cameraAxes(fromDevice: Vector3(x: 0, y: 1, z: 0))
        XCTAssertEqual(top.x, -1)
        XCTAssertEqual(top.y, 0)
        XCTAssertEqual(top.z, 0)
    }

    /// True north is recovered in any attitude -- flat on a map, upright in
    /// portrait, turned to landscape, aimed down at the water -- for any
    /// declination, either hemisphere's dip, and any yaw of the world frame.
    func testNorthIsRecoveredInAnyAttitude() throws {
        let attitudes: [(Double, Double, Double)] = [
            (0, 0, 0), (37, -25, 0), (200, -60, 90), (-75, -89, -90), (120, 10, 180),
            (15, -40, 33), (300, 5, -90), (90, -90, 0),
        ]
        for trueNorthDegrees in [-90.0, 12, 170] {
            let trueNorth = PlaneVector(x: cos(trueNorthDegrees * .pi / 180),
                                        z: sin(trueNorthDegrees * .pi / 180))
            for declination in [-12.0, 0, 7.5] {
                // Magnetic north lies `declination` clockwise of true north.
                let magnetic = trueNorth.rotated(by: declination * .pi / 180)
                for dip in [-1.0, 1.0] {
                    let field = (x: 19 * magnetic.x, y: -45 * dip, z: 19 * magnetic.z)
                    for (yaw, pitch, roll) in attitudes {
                        let p = attitude(yaw: yaw, pitch: pitch, roll: roll)
                        let reading = try XCTUnwrap(compassReading(
                            gravity: inDevice((0, -1, 0), pose: p),
                            magneticField: inDevice(field, pose: p),
                            pose: p, declinationDegrees: declination))
                        let label = "north \(trueNorthDegrees), decl \(declination), dip \(dip), "
                            + "attitude \(yaw) \(pitch) \(roll)"
                        XCTAssertEqual(reading.north.x, trueNorth.x, accuracy: 1e-9, label)
                        XCTAssertEqual(reading.north.z, trueNorth.z, accuracy: 1e-9, label)
                        XCTAssertEqual(reading.tiltMismatchDegrees, 0, accuracy: 1e-5, label)
                        XCTAssertEqual(reading.horizontalMicrotesla, 19, accuracy: 1e-9, label)
                        XCTAssertEqual(reading.fieldMicrotesla, hypot(19, 45), accuracy: 1e-9)
                    }
                }
            }
        }
    }

    /// The motion sample and the camera pose disagreeing about which way is
    /// down -- taken at different moments, or in different axes -- is reported.
    func testAMotionSampleFromAnotherMomentShowsAsATiltMismatch() throws {
        let now = attitude(yaw: 30, pitch: -20, roll: 0)
        let earlier = attitude(yaw: 30, pitch: -26, roll: 0)
        let reading = try XCTUnwrap(compassReading(
            gravity: inDevice((0, -1, 0), pose: earlier),
            magneticField: inDevice((19, -45, 0), pose: earlier),
            pose: now, declinationDegrees: 0))
        XCTAssertEqual(reading.tiltMismatchDegrees, 6, accuracy: 1e-6)
    }

    func testAFieldWithNoHorizontalPartGivesNoReading() {
        let p = attitude(yaw: 0, pitch: -30, roll: 0)
        XCTAssertNil(compassReading(gravity: inDevice((0, -1, 0), pose: p),
                                    magneticField: inDevice((0, -50, 0), pose: p),
                                    pose: p, declinationDegrees: 0))
    }

    func testTheAverageIgnoresOutliersAndWrapsAroundPi() throws {
        var averager = CompassAverager(windowSeconds: 100, minimumReadings: 10)
        var noise = DeterministicNormals(seed: 3)
        let truth = 179.0 * .pi / 180   // readings either side of +-180 degrees
        for k in 0..<60 {
            let angle = truth + 1 * .pi / 180 * noise.next()
            averager.add(PlaneVector(x: cos(angle), z: sin(angle)), at: Double(k) * 0.1)
        }
        for k in 0..<5 {   // a few wild ones
            let angle = truth + 1.3
            averager.add(PlaneVector(x: cos(angle), z: sin(angle)), at: 6 + Double(k) * 0.1)
        }
        let estimate = try XCTUnwrap(averager.estimate)
        XCTAssertEqual(wrapAngle(estimate.north.angle - truth) * 180 / .pi, 0, accuracy: 0.5)
        XCTAssertEqual(estimate.readings, 60, "the wild readings are dropped")
        XCTAssertGreaterThan(estimate.spreadDegrees, 0.5)
        XCTAssertLessThan(estimate.spreadDegrees, 2.5)
    }

    func testTheAverageNeedsEnoughReadingsAndForgetsOldOnes() {
        var averager = CompassAverager(windowSeconds: 5, minimumReadings: 10)
        for k in 0..<9 { averager.add(PlaneVector(x: 1, z: 0), at: Double(k) * 0.1) }
        XCTAssertNil(averager.estimate, "too few readings to trust")
        averager.add(PlaneVector(x: 1, z: 0), at: 1)
        XCTAssertNotNil(averager.estimate)
        averager.add(PlaneVector(x: 0, z: 1), at: 10)
        XCTAssertEqual(averager.count, 1, "readings older than the window are gone")
        XCTAssertNil(averager.estimate)
    }
}

// MARK: - lining up

final class MapPlacementTests: XCTestCase {
    private let site = GeoPoint(latitude: 54.7753, longitude: -1.5849)

    /// The truth: the phone at the world origin, which is the map's origin;
    /// north along world -Z.  The section runs 80 m across the river, its near
    /// end 3 m from the phone.
    private func truth() throws -> GeoRegistration {
        try GeoRegistration(origin: site, originWorld: PlanePoint(x: 0, z: 0),
                            north: PlaneVector(x: 0, z: -1))
    }

    private func ends(_ r: GeoRegistration) -> (GeoPoint, GeoPoint) {
        (r.plane.point(east: 1, north: 3), r.plane.point(east: 20, north: 80.5))
    }

    /// What GPS and the compass give: the map shifted by `shift` and turned by
    /// `turnDegrees` about the phone.
    private func measured(_ truth: GeoRegistration, shift: PlaneVector,
                          turnDegrees: Double) -> GeoRegistration {
        truth.rotated(by: turnDegrees * .pi / 180, about: PlanePoint(x: 0, z: 0))
            .translated(by: shift)
    }

    private func assertSame(_ a: PlanePoint, _ b: PlanePoint, accuracy: Double = 1e-6,
                            _ message: String = "", line: UInt = #line) {
        XCTAssertEqual(a.x, b.x, accuracy: accuracy, message, line: line)
        XCTAssertEqual(a.z, b.z, accuracy: accuracy, message, line: line)
    }

    func testWithNothingTappedTheMapIsPlacedWhereGPSAndTheCompassPutIt() throws {
        let t = try truth()
        let (start, end) = ends(t)
        let m = measured(t, shift: PlaneVector(x: 3, z: -4), turnDegrees: 8)
        let placed = try placeMapSection(start: start, end: end, registration: m)
        assertSame(placed.start, m.world(start))
        assertSame(placed.end, m.world(end))
        XCTAssertEqual(placed.lengthM, t.plane.distance(start, end), accuracy: 1e-9)
        XCTAssertEqual(placed.startShiftM, 0)
        XCTAssertEqual(placed.turnDegrees, 0)
    }

    /// The pin removes the GPS error; the compass error remains.
    func testPinningTheNearEndShiftsTheMapOntoIt() throws {
        let t = try truth()
        let (start, end) = ends(t)
        let m = measured(t, shift: PlaneVector(x: 3, z: -4), turnDegrees: 0)
        let placed = try placeMapSection(start: start, end: end, registration: m,
                                         startPin: t.world(start))
        assertSame(placed.start, t.world(start))
        assertSame(placed.end, t.world(end), "with no compass error the far end follows")
        XCTAssertEqual(placed.startShiftM, 5, accuracy: 1e-9)
        XCTAssertEqual(placed.turnDegrees, 0, accuracy: 1e-9)
    }

    /// The sighting removes the compass error: the map turns about the camera
    /// until the far end lies on the bearing tapped.
    func testSightingTheFarEndTurnsTheMapAboutTheCamera() throws {
        let t = try truth()
        let (start, end) = ends(t)
        let m = measured(t, shift: PlaneVector(x: 0, z: 0), turnDegrees: -12)
        let camera = PlanePoint(x: 0, z: 0)
        // Only the bearing counts: tap anywhere along it, near or far.
        let along = t.world(end) - camera
        let sighting = Sighting(from: camera, direction: along * 0.37)
        let placed = try placeMapSection(start: start, end: end, registration: m,
                                         endSighting: sighting)
        assertSame(placed.start, t.world(start))
        assertSame(placed.end, t.world(end))
        XCTAssertEqual(placed.turnDegrees, 12, accuracy: 1e-9)
    }

    /// Both: neither GPS nor the compass is left in the answer, however wrong
    /// they were.
    func testPinAndSightingTogetherPlaceTheSectionExactly() throws {
        let t = try truth()
        let (start, end) = ends(t)
        let m = measured(t, shift: PlaneVector(x: -6, z: 4.5), turnDegrees: 17)
        // Filmed from a step back and to the side of the near end.
        let camera = PlanePoint(x: -2, z: 4)
        let placed = try placeMapSection(
            start: start, end: end, registration: m,
            startPin: t.world(start),
            endSighting: Sighting(from: camera, through: t.world(end)))
        assertSame(placed.start, t.world(start))
        assertSame(placed.end, t.world(end))
        XCTAssertEqual(placed.lengthM, t.plane.distance(start, end), accuracy: 1e-9)
        // And so does every other point of the map.
        let elsewhere = t.plane.point(east: -30, north: 45)
        assertSame(placed.registration.world(elsewhere), t.world(elsewhere))
    }

    /// From a bridge well downstream of the section, the sighting crosses the
    /// circle twice; the crossing nearer the compass's guess is the one.
    func testOfTwoCrossingsTheOneNearerTheCompassIsTaken() throws {
        let t = try truth()
        let start = t.plane.point(east: 0, north: 50)
        let end = t.plane.point(east: 40, north: 50)
        let m = measured(t, shift: PlaneVector(x: 0, z: 0), turnDegrees: 4)
        let camera = PlanePoint(x: -10, z: 0)
        let placed = try placeMapSection(
            start: start, end: end, registration: m,
            startPin: t.world(start),
            endSighting: Sighting(from: camera, through: t.world(end)))
        assertSame(placed.end, t.world(end))
    }

    func testASightingThatCannotReachIsRefused() throws {
        let t = try truth()
        let (start, end) = ends(t)
        // A bearing pointing well away from where any 78 m section could end.
        let sighting = Sighting(from: PlanePoint(x: 0, z: 0), direction: PlaneVector(x: 0, z: 1))
        let pin = t.world(start)
        XCTAssertThrowsError(try placeMapSection(
            start: start, end: end, registration: t,
            startPin: PlanePoint(x: pin.x + 200, z: pin.z),
            endSighting: sighting)) { error in
            guard case MapPlacementError.sightingMisses = error else {
                return XCTFail("\(error)")
            }
        }
    }

    func testAZeroLengthSectionIsRefused() throws {
        let t = try truth()
        XCTAssertThrowsError(try placeMapSection(start: site, end: site, registration: t)) {
            XCTAssertEqual($0 as? MapPlacementError, .zeroLength)
        }
    }

    func testTheUncertaintyGrowsWithRangeTimesTheHeadingError() {
        XCTAssertEqual(mapPlacementUncertaintyM(rangeM: 0, gpsAccuracyM: 4, headingSigmaDegrees: 5),
                       4, accuracy: 1e-12)
        let far = mapPlacementUncertaintyM(rangeM: 100, gpsAccuracyM: 4, headingSigmaDegrees: 5)
        XCTAssertEqual(far, hypot(4, 100 * 5 * .pi / 180), accuracy: 1e-9)
    }
}

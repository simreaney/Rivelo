//  GeoRegistrar.swift
//  Where the phone is on the map, and which way north lies in ARKit's world
//  frame, measured while the map is open.
//
//  The arithmetic is RiveloKit's (`GeoReference.swift`); this file only feeds it.
//  Two sensors, each paired with the ARKit camera at the moment it reports:
//
//  * Core Location's fix, with the camera's position when it arrived: the
//    translation between the map and the world;
//  * Core Motion's calibrated magnetic field and gravity, both in the phone's
//    own axes, carried into world axes through the camera's rotation: north
//    in the world frame.  Core Motion's attitude would do the same job, but
//    which way round its rotation matrix goes is not documented, and a
//    transpose here would mirror the map.  The two vectors need no convention
//    beyond ARKit's documented camera axes, and gravity checks those: carried
//    the same way, it must point down the world's -Y.
//
//  Declination -- how far magnetic north lies from true north, which the map
//  is drawn to -- comes from Core Location's heading, the difference between
//  its true and magnetic readings.  The magnetic readings are averaged on
//  their own and the declination applied once, so a reading taken before the
//  declination was known is not wasted.
//
//  The phone need not point anywhere in particular: the field and gravity
//  give north in any attitude, so the readings taken while the user looks at
//  the map are as good as any.  Readings taken while the phone turns quickly
//  are dropped -- the motion sample and the camera pose are a frame or two
//  apart -- and so are those whose gravity disagrees with ARKit's about which
//  way is down.

import CoreLocation
import CoreMotion
import Foundation
import RiveloKit

/// What the map needs to be placed in the world.
struct GeoFix: Equatable {
    let registration: GeoRegistration
    /// Core Location's horizontal accuracy for the fix used, metres.
    let gpsAccuracyM: Double
    /// How far the compass's north may be out, degrees.
    let headingSigmaDegrees: Double
    /// The camera's position on the water plane when the fix arrived: where
    /// the phone was, in the world.
    var phoneWorld: PlanePoint { registration.originWorld }
}

final class GeoRegistrar: NSObject, ObservableObject {
    @Published private(set) var authorization: CLAuthorizationStatus
    /// The location fix in use.
    @Published private(set) var location: CLLocation?
    /// North, averaged so far: magnetic until `declinationDegrees` is known.
    @Published private(set) var compass: CompassEstimate?
    /// What is wrong with the compass, in words, while something is.
    @Published private(set) var compassNote: String?
    @Published private(set) var declinationDegrees: Double?
    @Published private(set) var isRunning = false

    /// The ARKit camera pose now.  The model wires it to the capture session.
    var currentPose: () -> CameraPose? = { nil }

    private let locationManager = CLLocationManager()
    private let motion = CMMotionManager()
    /// Where the camera was on the water plane when `location` arrived.
    private var locationWorld: PlanePoint?
    private var headingAccuracyDegrees: Double?
    private var averager = CompassAverager()
    /// Readings taken since the compass was last published; it is published a
    /// few times a second, not at the sensor's rate.
    private var unpublished = 0

    /// Turning faster than this, rad/s, and a motion sample a frame away from
    /// the camera pose is a degree or more out: the reading is not used.
    static let maximumTurnRate = 0.35
    /// Gravity from Core Motion and from ARKit disagreeing by more than this,
    /// degrees, means the two were not read at the same moment.
    static let maximumTiltMismatch = 3.0
    /// The Earth's field is 25 to 65 microtesla everywhere; outside this range
    /// something nearby is distorting it.
    static let plausibleField = 20.0...70.0

    override init() {
        authorization = locationManager.authorizationStatus
        super.init()
        locationManager.delegate = self
        locationManager.desiredAccuracy = kCLLocationAccuracyBest
        locationManager.distanceFilter = kCLDistanceFilterNone
        locationManager.headingFilter = kCLHeadingFilterNone
        motion.deviceMotionUpdateInterval = 1.0 / 30
    }

    // MARK: - running

    /// Start measuring, from nothing: an earlier run may have been in another
    /// world frame.
    func start() {
        guard !isRunning else { return }
        isRunning = true
        averager.reset()
        compass = nil
        compassNote = nil
        location = nil
        locationWorld = nil
        unpublished = 0

        if authorization == .notDetermined {
            locationManager.requestWhenInUseAuthorization()
        }
        locationManager.startUpdatingLocation()
        if CLLocationManager.headingAvailable() {
            locationManager.startUpdatingHeading()
        }

        guard motion.isDeviceMotionAvailable,
              CMMotionManager.availableAttitudeReferenceFrames()
                .contains(.xMagneticNorthZVertical) else {
            compassNote = "This device has no compass, so the map cannot be turned to match "
                + "the camera."
            return
        }
        // A magnetometer reference frame, so that the calibrated field is
        // delivered; the attitude itself is not used.
        motion.startDeviceMotionUpdates(using: .xMagneticNorthZVertical, to: .main) {
            [weak self] sample, _ in
            guard let self, let sample else { return }
            self.take(sample)
        }
    }

    func stop() {
        guard isRunning else { return }
        isRunning = false
        locationManager.stopUpdatingLocation()
        locationManager.stopUpdatingHeading()
        motion.stopDeviceMotionUpdates()
    }

    /// The map's place in the world, once there is a fix, a compass and a
    /// declination.
    var fix: GeoFix? {
        guard let location, let locationWorld, let compass, let declinationDegrees else { return nil }
        let north = compass.north.rotated(by: -declinationDegrees * .pi / 180)
        let origin = GeoPoint(latitude: location.coordinate.latitude,
                              longitude: location.coordinate.longitude)
        guard let registration = try? GeoRegistration(origin: origin, originWorld: locationWorld,
                                                      north: north) else { return nil }
        // Core Location's own estimate is the honest one for bias, which no
        // amount of averaging removes; the readings' spread covers a compass
        // that is merely jittery.  Never better than a degree.
        let sigma = max(compass.spreadDegrees, headingAccuracyDegrees ?? 0, 1)
        return GeoFix(registration: registration, gpsAccuracyM: location.horizontalAccuracy,
                      headingSigmaDegrees: sigma)
    }

    // MARK: - the compass

    private func take(_ sample: CMDeviceMotion) {
        let field = sample.magneticField
        guard field.accuracy != .uncalibrated else {
            compassNote = "The compass needs calibrating: move the phone slowly in a figure of "
                + "eight for a few seconds."
            return
        }
        let spin = sample.rotationRate
        guard (spin.x * spin.x + spin.y * spin.y + spin.z * spin.z).squareRoot()
                < Self.maximumTurnRate else { return }
        guard let pose = currentPose(),
              let reading = compassReading(
                gravity: Vector3(x: sample.gravity.x, y: sample.gravity.y, z: sample.gravity.z),
                magneticField: Vector3(x: field.field.x, y: field.field.y, z: field.field.z),
                pose: pose, declinationDegrees: 0),
              reading.tiltMismatchDegrees < Self.maximumTiltMismatch else { return }

        averager.add(reading.north, at: sample.timestamp)
        unpublished += 1
        guard unpublished >= 5 || compass == nil else { return }
        unpublished = 0
        compass = averager.estimate
        compassNote = Self.plausibleField.contains(reading.fieldMicrotesla)
            ? nil
            : "The magnetic field here reads \(Int(reading.fieldMicrotesla.rounded())) µT, "
                + "outside the Earth's 25 to 65: something magnetic nearby -- steel in a "
                + "bridge, a car -- is bending the compass. Line the section up on the camera "
                + "afterwards."
    }
}

// MARK: - Core Location

extension GeoRegistrar: CLLocationManagerDelegate {
    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        authorization = manager.authorizationStatus
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard isRunning else { return }
        for fresh in locations {
            guard fresh.horizontalAccuracy >= 0,
                  abs(fresh.timestamp.timeIntervalSinceNow) < 15 else { continue }
            // A fix much worse than the one in hand -- a coarse cell-tower
            // fix arriving after a good GPS one -- is not taken, unless the
            // one in hand has gone stale.
            if let held = location,
               fresh.horizontalAccuracy > max(1.5 * held.horizontalAccuracy, 5),
               abs(held.timestamp.timeIntervalSinceNow) < 30 { continue }
            // Paired with where the camera is now: the phone is wherever the
            // fix says, in the world, at this moment.
            guard let pose = currentPose() else { continue }
            let position = pose.position
            location = fresh
            locationWorld = PlanePoint(x: position.x, z: position.z)
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateHeading heading: CLHeading) {
        guard heading.trueHeading >= 0, heading.headingAccuracy >= 0 else { return }
        var difference = heading.trueHeading - heading.magneticHeading
        difference -= 360 * (difference / 360).rounded()
        declinationDegrees = difference
        headingAccuracyDegrees = heading.headingAccuracy
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        // `locationUnknown` is transient, and the others leave `location` as
        // it was; the sheet shows what is missing either way.
    }
}

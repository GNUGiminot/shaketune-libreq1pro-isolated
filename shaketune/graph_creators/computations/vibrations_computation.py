# Shake&Tune: 3D printer analysis tools
#
# Copyright (C) 2024 Félix Boisselier <felix@fboisselier.fr> (Frix_x on Discord)
# Licensed under the GNU General Public License v3.0 (GPL-3.0)
#
# File: vibrations_computation.py
# Description: Computation implementation for machine vibrations analysis

import math
import os
import re
from typing import List, Optional, Tuple

import numpy as np

from ...helpers.accelerometer import Measurement
from ...helpers.common_func import compute_mechanical_parameters, detect_peaks, identify_low_energy_zones
from ...helpers.console_output import ConsoleOutput
from ...helpers.motors_config_parser import Motor
from .. import get_shaper_calibrate_module, process_accelerometer_data_compat
from ..base_models import GraphMetadata
from ..computation_results import VibrationsResult

PEAKS_DETECTION_THRESHOLD = 0.05
PEAKS_RELATIVE_HEIGHT_THRESHOLD = 0.04
CURVE_SIMILARITY_SIGMOID_K = 0.5
SPEEDS_VALLEY_DETECTION_THRESHOLD = 0.7  # Lower is more sensitive
SPEEDS_AROUND_PEAK_DELETION = 3  # to delete +-3mm/s around a peak
ANGLES_VALLEY_DETECTION_THRESHOLD = 1.1  # Lower is more sensitive


class VibrationsComputation:
    """Computation for machine vibrations analysis"""

    def __init__(
        self,
        measurements: List[Measurement],
        kinematics: str,
        accel: float,
        max_freq: float,
        motors: Optional[List[Motor]],
        st_version: str,
    ):
        self.measurements = measurements
        self.kinematics = kinematics
        self.accel = accel
        self.max_freq = max_freq
        self.motors = motors
        self.st_version = st_version

    def compute(self) -> VibrationsResult:
        """Perform vibrations analysis computation"""
        if self.kinematics in {'cartesian', 'limited_cartesian', 'corexz', 'limited_corexz'}:
            main_angles = [0, 90]
        elif self.kinematics in {'corexy', 'limited_corexy'}:
            main_angles = [45, 135]
        else:
            raise ValueError('Only Cartesian, CoreXY and CoreXZ kinematics are supported by this tool at the moment!')

        psds = {}
        psds_sum = {}
        repeats = {}
        target_freqs_initialized = False
        target_freqs = None

        shaper_calibrate, _ = get_shaper_calibrate_module()

        for measurement in self.measurements:
            data = np.array(measurement['samples'])
            if data is None:
                continue  # Measurement data is not in the expected format or is empty, skip it

            angle, speed = self._extract_angle_and_speed(measurement['name'])
            freq_response = process_accelerometer_data_compat(shaper_calibrate, data)
            first_freqs = freq_response.freq_bins
            psd_sum = freq_response.psd_sum

            if not target_freqs_initialized:
                target_freqs = first_freqs[first_freqs <= self.max_freq]
                target_freqs_initialized = True

            psd_sum = psd_sum[first_freqs <= self.max_freq]
            first_freqs = first_freqs[first_freqs <= self.max_freq]

            # Initialize the angle dictionary if it doesn't exist
            if angle not in psds:
                psds[angle] = {}
                psds_sum[angle] = {}

            key = (angle, speed)
            count = repeats.get(key, 0) + 1
            repeats[key] = count
            interpolated = np.interp(target_freqs, first_freqs, psd_sum)
            energy = float(np.trapezoid(psd_sum, first_freqs))
            previous = psds[angle].get(speed, interpolated)
            psds[angle][speed] = previous + (interpolated - previous) / count
            previous_energy = psds_sum[angle].get(speed, energy)
            psds_sum[angle][speed] = previous_energy + (energy - previous_energy) / count

        if set(psds_sum) != set(main_angles):
            raise ValueError(f'Expected measurements at {main_angles} degrees')
        measured_angles = main_angles
        measured_speeds = sorted(psds_sum[main_angles[0]])
        if len(measured_speeds) < 2 or any(sorted(psds_sum[a]) != measured_speeds for a in main_angles):
            raise ValueError('Both directions must have the same grid of at least two measured speeds')

        # Precompute the variables used in plot functions
        all_angles, all_speeds, spectrogram_data = self._compute_dir_speed_spectrogram(
            measured_speeds, psds_sum, self.kinematics, main_angles
        )
        all_angles_energy = self._compute_angle_powers(spectrogram_data)
        sp_min_energy, sp_max_energy, sp_variance_energy, vibration_metric = self._compute_speed_powers(
            spectrogram_data
        )
        motor_profiles, global_motor_profile = self._compute_motor_profiles(
            target_freqs, psds, all_angles_energy, main_angles
        )

        symmetry_factor = self._compute_symmetry_analysis(all_angles, spectrogram_data, main_angles)
        ConsoleOutput.print(f'Machine estimated vibration symmetry: {symmetry_factor:.1f}%')

        # Analyze low variance ranges of vibration energy across all angles for each speed to identify clean speeds
        # and highlight them. Also find the peaks to identify speeds to avoid due to high resonances
        num_peaks, vibration_peaks, peaks_speeds = detect_peaks(
            vibration_metric,
            all_speeds,
            PEAKS_DETECTION_THRESHOLD * vibration_metric.max(),
            PEAKS_RELATIVE_HEIGHT_THRESHOLD,
            10,
            10,
        )
        formated_peaks_speeds = ['{:.1f}'.format(pspeed) for pspeed in peaks_speeds]
        ConsoleOutput.print(
            f'Vibrations peaks detected: {num_peaks} @ {", ".join(map(str, formated_peaks_speeds))} mm/s (avoid setting a speed near these values in your slicer print profile)'
        )

        good_speeds = identify_low_energy_zones(vibration_metric, SPEEDS_VALLEY_DETECTION_THRESHOLD)
        if good_speeds is not None:
            deletion_range = int(SPEEDS_AROUND_PEAK_DELETION / (all_speeds[1] - all_speeds[0]))
            peak_speed_indices = {pspeed: np.where(all_speeds == pspeed)[0][0] for pspeed in set(peaks_speeds)}

            # Filter and split ranges based on peak indices, avoiding overlaps
            good_speeds = self._filter_and_split_ranges(all_speeds, good_speeds, peak_speed_indices, deletion_range)

            # Add some logging about the good speeds found
            ConsoleOutput.print(f'Lowest vibrations speeds ({len(good_speeds)} ranges sorted from best to worse):')
            for idx, (start, end, _) in enumerate(good_speeds):
                ConsoleOutput.print(f'{idx + 1}: {all_speeds[start]:.1f} to {all_speeds[end]:.1f} mm/s')

        # Angle low energy valleys identification (good angles ranges) and print them to the console
        good_angles = identify_low_energy_zones(all_angles_energy, ANGLES_VALLEY_DETECTION_THRESHOLD)
        if good_angles is not None:
            ConsoleOutput.print(f'Lowest vibrations angles ({len(good_angles)} ranges sorted from best to worse):')
            for idx, (start, end, energy) in enumerate(good_angles):
                ConsoleOutput.print(
                    f'{idx + 1}: {all_angles[start]:.1f}° to {all_angles[end]:.1f}° (mean vibrations energy: {energy:.2f}% of max)'
                )

        # Motors infos and config differences check
        if self.motors is not None and len(self.motors) == 2:
            motors_config_differences = self.motors[0].compare_to(self.motors[1])
            if motors_config_differences is not None and self.kinematics in {'corexy', 'limited_corexy'}:
                ConsoleOutput.print(f'Warning: motors have different TMC configurations!\n{motors_config_differences}')
        else:
            motors_config_differences = None

        # Compute mechanical parameters and check the main resonant frequency of motors
        motor_fr, motor_zeta, motor_res_idx, lowfreq_max = compute_mechanical_parameters(
            global_motor_profile, target_freqs, 30
        )
        if lowfreq_max:
            ConsoleOutput.print(
                '[WARNING] There are a lot of low frequency vibrations that can alter the readings. This is probably due to the test being performed at too high an acceleration!'
            )
            ConsoleOutput.print(
                'Try lowering the ACCEL value and/or increasing the SIZE value before restarting the macro to ensure that only constant speeds are being recorded and that the dynamic behavior of the machine is not affecting the measurements'
            )
        if motor_zeta is not None:
            ConsoleOutput.print(
                f'Motors have a main resonant frequency at {motor_fr:.1f}Hz with an estimated damping ratio of {motor_zeta:.3f}'
            )
        else:
            ConsoleOutput.print(
                f'Motors have a main resonant frequency at {motor_fr:.1f}Hz but it was impossible to estimate a damping ratio.'
            )

        # Create metadata
        metadata = GraphMetadata(
            title='MACHINE VIBRATIONS ANALYSIS TOOL',
            version=self.st_version,
            additional_info={
                'kinematics': self.kinematics,
                'accel': self.accel,
            },
        )

        return VibrationsResult(
            metadata=metadata,
            measurements=self.measurements,
            all_speeds=all_speeds,
            all_angles=all_angles,
            all_angles_energy=all_angles_energy,
            good_speeds=good_speeds,
            good_angles=good_angles,
            kinematics=self.kinematics,
            accel=self.accel,
            motors=self.motors,
            motors_config_differences=motors_config_differences,
            symmetry_factor=symmetry_factor,
            spectrogram_data=spectrogram_data,
            sp_min_energy=sp_min_energy,
            sp_max_energy=sp_max_energy,
            sp_variance_energy=sp_variance_energy,
            vibration_metric=vibration_metric,
            motor_profiles=motor_profiles,
            global_motor_profile=global_motor_profile,
            num_peaks=num_peaks,
            vibration_peaks=vibration_peaks,
            target_freqs=target_freqs,
            main_angles=main_angles,
            max_freq=self.max_freq,
            motor_fr=motor_fr,
            motor_zeta=motor_zeta,
            motor_res_idx=motor_res_idx,
        )

    def _compute_motor_profiles(
        self,
        freqs: np.ndarray,
        psds: dict,
        all_angles_energy: dict,
        measured_angles: Optional[List[int]] = None,
        energy_amplification_factor: int = 2,
    ) -> Tuple[dict, np.ndarray]:
        """Calculate motor frequency profiles based on the measured Power Spectral Density (PSD) measurements"""
        if measured_angles is None:
            measured_angles = [0, 90]

        motor_profiles = {}
        weighted_sum_profiles = np.zeros_like(freqs)
        total_weight = 0
        conv_filter = np.ones(20) / 20

        # Creating the PSD motor profiles for each angles
        for angle in measured_angles:
            # Calculate the sum of PSDs for the current angle and then convolve
            sum_curve = np.sum(np.array([psds[angle][speed] for speed in psds[angle]]), axis=0)
            motor_profiles[angle] = np.convolve(sum_curve / len(psds[angle]), conv_filter, mode='same')

            # Calculate weights
            angle_energy = (
                all_angles_energy[angle] ** energy_amplification_factor
            )  # First weighting factor is based on the total vibrations of the machine at the specified angle
            curve_area = (
                np.trapezoid(motor_profiles[angle], freqs) ** energy_amplification_factor
            )  # Additional weighting factor is based on the area under the current motor profile at this specified angle
            total_angle_weight = angle_energy * curve_area

            # Update weighted sum profiles to get the global motor profile
            weighted_sum_profiles += motor_profiles[angle] * total_angle_weight
            total_weight += total_angle_weight

        # Creating a global average motor profile that is the weighted average of all the PSD motor profiles
        global_motor_profile = weighted_sum_profiles / total_weight if total_weight != 0 else weighted_sum_profiles

        return motor_profiles, global_motor_profile

    def _compute_dir_speed_spectrogram(
        self,
        measured_speeds: List[float],
        data: dict,
        kinematics: str = 'cartesian',
        measured_angles: Optional[List[int]] = None,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Compute directional speed spectrogram using trigonometry to project motor vibrations"""
        if measured_angles is None:
            measured_angles = [0, 90]

        # We want to project the motor vibrations measured on their own axes on the [0, 360] range
        spectrum_angles = np.linspace(0, 360, 720)  # One point every 0.5 degrees
        spectrum_speeds = np.linspace(min(measured_speeds), max(measured_speeds), len(measured_speeds) * 6)

        # Treat the stationary motor as zero and interpolate only within known bounds.
        speed_grid = [0.0, *measured_speeds]
        energy_1 = [0.0, *(data[measured_angles[0]][s] for s in measured_speeds)]
        energy_2 = [0.0, *(data[measured_angles[1]][s] for s in measured_speeds)]
        radians = np.deg2rad(spectrum_angles)
        x = np.cos(radians)
        y = np.sin(radians)
        if kinematics in {'corexy', 'limited_corexy'}:
            x, y = (x + y) / math.sqrt(2), (x - y) / math.sqrt(2)
        speeds = np.abs(np.outer(x, spectrum_speeds))
        spectrum_vibrations = np.interp(speeds, speed_grid, energy_1)
        speeds = np.abs(np.outer(y, spectrum_speeds))
        spectrum_vibrations += np.interp(speeds, speed_grid, energy_2)

        return spectrum_angles, spectrum_speeds, spectrum_vibrations

    def _compute_angle_powers(self, spectrogram_data: np.ndarray) -> np.ndarray:
        """Compute angle powers from spectrogram data"""
        angles_powers = np.trapezoid(spectrogram_data, axis=1)

        # Since we want to plot it on a continuous polar plot later on, we need to append parts of
        # the array to start and end of it to smooth transitions when doing the convolution
        # and get the same value at modulo 360. Then we return the array without the extras
        extended_angles_powers = np.concatenate([angles_powers[-9:], angles_powers, angles_powers[:9]])
        convolved_extended = np.convolve(extended_angles_powers, np.ones(15) / 15, mode='same')

        return convolved_extended[9:-9]

    def _compute_speed_powers(self, spectrogram_data: np.ndarray, smoothing_window: int = 15) -> np.ndarray:
        """Compute speed powers from spectrogram data"""
        min_values = np.amin(spectrogram_data, axis=0)
        max_values = np.amax(spectrogram_data, axis=0)
        var_values = np.var(spectrogram_data, axis=0)

        # rescale the variance to the same range as max_values to plot it on the same graph
        if var_values.max() > 0:
            var_values = var_values / var_values.max() * max_values.max()

        # Create a vibration metric that is the product of the max values and the variance to quantify the best
        # speeds that have at the same time a low global energy level that is also consistent at every angles
        vibration_metric = max_values * var_values

        # utility function to pad and smooth the data avoiding edge effects
        conv_filter = np.ones(smoothing_window) / smoothing_window
        window = int(smoothing_window / 2)

        def pad_and_smooth(data: np.ndarray) -> np.ndarray:
            data_padded = np.pad(data, (window,), mode='edge')
            smoothed_data = np.convolve(data_padded, conv_filter, mode='valid')
            return smoothed_data

        # Stack the arrays and apply padding and smoothing in batch
        data_arrays = np.stack([min_values, max_values, var_values, vibration_metric])
        smoothed_arrays = np.array([pad_and_smooth(data) for data in data_arrays])

        return smoothed_arrays

    def _filter_and_split_ranges(
        self,
        all_speeds: np.ndarray,
        good_speeds: List[Tuple[int, int, float]],
        peak_speed_indices: dict,
        deletion_range: int,
    ) -> List[Tuple[int, int, float]]:
        """Filter and split the good_speed ranges"""
        # Process each range to filter out and split based on peak indices
        filtered_good_speeds = []
        for start, end, energy in good_speeds:
            start_speed, end_speed = all_speeds[start], all_speeds[end]
            # Identify peaks that intersect with the current speed range
            intersecting_peaks_indices = [
                idx for speed, idx in peak_speed_indices.items() if start_speed <= speed <= end_speed
            ]

            if not intersecting_peaks_indices:
                filtered_good_speeds.append((start, end, energy))
            else:
                intersecting_peaks_indices.sort()
                current_start = start

                for peak_index in intersecting_peaks_indices:
                    before_peak_end = max(current_start, peak_index - deletion_range)
                    if current_start < before_peak_end:
                        filtered_good_speeds.append((current_start, before_peak_end, energy))
                    current_start = peak_index + deletion_range + 1

                if current_start < end:
                    filtered_good_speeds.append((current_start, end, energy))

        # Sorting by start point once and then merge overlapping ranges
        sorted_ranges = sorted(filtered_good_speeds, key=lambda x: x[0])
        merged_ranges = [sorted_ranges[0]]

        for current in sorted_ranges[1:]:
            last_merged_start, last_merged_end, last_merged_energy = merged_ranges[-1]
            if current[0] <= last_merged_end:
                new_end = max(last_merged_end, current[1])
                new_energy = min(last_merged_energy, current[2])
                merged_ranges[-1] = (last_merged_start, new_end, new_energy)
            else:
                merged_ranges.append(current)

        return merged_ranges

    def _compute_symmetry_analysis(
        self, all_angles: np.ndarray, spectrogram_data: np.ndarray, measured_angles: Optional[List[int]] = None
    ) -> float:
        """Compute symmetry score that reflects the spectrogram apparent symmetry"""
        if measured_angles is None:
            measured_angles = [0, 90]

        total_spectrogram_angles = len(all_angles)
        half_spectrogram_angles = total_spectrogram_angles // 2

        # Extend the spectrogram by adding half to the beginning (in order to not get an out of bounds error later)
        extended_spectrogram = np.concatenate((spectrogram_data[-half_spectrogram_angles:], spectrogram_data), axis=0)

        # Calculate the split index directly within the slicing
        midpoint_angle = np.mean(measured_angles)
        split_index = int(midpoint_angle * (total_spectrogram_angles / 360) + half_spectrogram_angles)
        half_segment_length = half_spectrogram_angles // 2

        # Slice out the two segments of the spectrogram and flatten them for comparison
        segment_1_flattened = extended_spectrogram[split_index - half_segment_length : split_index].flatten()
        segment_2_flattened = extended_spectrogram[split_index : split_index + half_segment_length].flatten()

        # Compute the correlation coefficient between the two segments of spectrogram
        correlation = np.corrcoef(segment_1_flattened, segment_2_flattened)[0, 1]
        if not np.isfinite(correlation):
            return 0.0
        percentage_correlation_biased = (100 * max(0.0, correlation) ** 0.75) + 10

        return np.clip(0, 100, percentage_correlation_biased)

    def _extract_angle_and_speed(self, logname: str) -> Tuple[float, float]:
        """Extract from the measurement name the angle and speed of the tested movement"""
        match = re.search(r'an(\d+)_(\d+)sp(\d+)_(\d+)(?:_|$)', os.path.basename(logname))
        if not match:
            raise ValueError(f'Invalid vibration measurement name: {logname}')
        a, da, speed, ds = match.groups()
        angle, speed = float(f'{a}.{da}'), float(f'{speed}.{ds}')
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError(f'Invalid measurement speed: {logname}')
        return angle, speed

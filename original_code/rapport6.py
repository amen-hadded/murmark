import os
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import tkinter as tk
from tkinter import filedialog, ttk, messagebox, scrolledtext
import threading
from scipy.fftpack import dct, idct
import pywt
from pydub import AudioSegment
import zlib
import tempfile
from scipy import signal
import librosa
import pickle
import random
import time
from datetime import datetime
from mutagen.flac import FLAC
from mutagen.aiff import AIFF

# Constantes
LOSSLESS_FORMATS = ["wav", "flac", "aiff"]
LOSSY_FORMATS = ["mp3", "aac", "ogg", "wma", "m4a", "opus"]

SUPPORTED_EXTENSIONS = [
    ("Tous fichiers audio", "*.wav *.flac *.aiff *.mp3 *.ogg *.aac *.m4a *.opus *.wma"),
    ("Fichiers audio sans perte (WAV, FLAC, AIFF)", "*.wav *.flac *.aiff"),
    ("Fichiers audio compressés (MP3, OGG, etc.)", "*.mp3 *.ogg *.aac *.m4a *.opus *.wma"),
    ("WAV", "*.wav"),
    ("FLAC", "*.flac"),
    ("AIFF", "*.aiff"),
    ("MP3", "*.mp3"),
    ("OGG", "*.ogg"),
    ("AAC", "*.aac"),
    ("M4A", "*.m4a"),
    ("OPUS", "*.opus"),
    ("WMA", "*.wma"),
]

def get_audio_format(filepath):
    ext = os.path.splitext(filepath)[1].lower().replace('.', '')
    return ext if ext else None

def is_lossless(fmt):
    return fmt in LOSSLESS_FORMATS

# Classe principale pour le watermarking audio
class AudioWatermarker:
    def __init__(self):
        self.segment_length = 2048
        self.seed = 42
        self.modulation_strength = 0.005
        self.band_lower_pct = 33
        self.band_upper_pct = 66
        self.dwt_level = 1
        self.dwt_wavelet = 'haar'
        self.dwt_coeff_type = 'cA'
        self.n_coeffs = 5

    def audio_to_numpy(self, audio_source):
        fmt = get_audio_format(audio_source)
        if fmt is None:
            raise ValueError("Format de fichier non supporté.")
        audio_seg = AudioSegment.from_file(audio_source, format=fmt)
        if audio_seg.channels > 1:
            audio_seg = audio_seg.set_channels(1)
        samples = np.array(audio_seg.get_array_of_samples()).astype(np.float32)
        samples /= 32768.0
        return samples, audio_seg.frame_rate, fmt

    def numpy_to_audio(self, samples, sample_rate, output_path, fmt):
        samples = np.clip(samples, -1, 1)
        samples = (samples * 32768).astype(np.int16)
        audio_seg = AudioSegment(
            samples.tobytes(),
            frame_rate=sample_rate,
            sample_width=2,
            channels=1
        )
        export_kwargs = {}
        if fmt in LOSSY_FORMATS:
            export_kwargs["bitrate"] = "320k"
        audio_seg.export(output_path, format=fmt, **export_kwargs)

    def numpy_to_audio_bytes(self, samples, sample_rate, fmt):
        samples = np.clip(samples, -1, 1)
        samples = (samples * 32768).astype(np.int16)
        audio_seg = AudioSegment(
            samples.tobytes(),
            frame_rate=sample_rate,
            sample_width=2,
            channels=1
        )
        with tempfile.NamedTemporaryFile(suffix=f".{fmt}", delete=False) as tmpfile:
            tmp_path = tmpfile.name
        export_kwargs = {}
        if fmt in LOSSY_FORMATS:
            export_kwargs["bitrate"] = "320k"
        audio_seg.export(tmp_path, format=fmt, **export_kwargs)
        with open(tmp_path, "rb") as f:
            audio_bytes = f.read()
        os.remove(tmp_path)
        return audio_bytes

    def audio_bytes_to_numpy(self, audio_bytes, fmt):
        with tempfile.NamedTemporaryFile(suffix=f".{fmt}", delete=False) as tmpfile:
            tmp_path = tmpfile.name
            tmpfile.write(audio_bytes)
        samples, sr, _ = self.audio_to_numpy(tmp_path)
        os.remove(tmp_path)
        return samples, sr

    # -------------- Hamming 7,4 --------------
    def hamming_encode_bitblock(self, nibble):
        if len(nibble) != 4:
            raise ValueError("La taille du bloc doit être de 4 bits")
        d1, d2, d3, d4 = nibble
        p1 = d1 ^ d2 ^ d4
        p2 = d1 ^ d3 ^ d4
        p3 = d2 ^ d3 ^ d4
        return [p1, p2, d1, p3, d2, d3, d4]

    def hamming_decode_bitblock(self, block):
        if len(block) != 7:
            raise ValueError("La taille du bloc doit être de 7 bits")
        p1, p2, d1, p3, d2, d3, d4 = block
        c1 = p1 ^ d1 ^ d2 ^ d4
        c2 = p2 ^ d1 ^ d3 ^ d4
        c3 = p3 ^ d2 ^ d3 ^ d4
        syndrome = (c1 * 1) + (c2 * 2) + (c3 * 4)
        if syndrome > 0:
            if syndrome == 1:    p1 = 1 - p1
            elif syndrome == 2:  p2 = 1 - p2
            elif syndrome == 3:  d1 = 1 - d1
            elif syndrome == 4:  p3 = 1 - p3
            elif syndrome == 5:  d2 = 1 - d2
            elif syndrome == 6:  d3 = 1 - d3
            elif syndrome == 7:  d4 = 1 - d4
        return [d1, d2, d3, d4]

    def hamming_encode_bitstring(self, bit_list):
        if len(bit_list) % 4 != 0:
            padding = 4 - (len(bit_list) % 4)
            bit_list.extend([0] * padding)
        encoded = []
        for i in range(0, len(bit_list), 4):
            nibble = bit_list[i:i+4]
            encoded.extend(self.hamming_encode_bitblock(nibble))
        return encoded

    def hamming_decode_bitstring(self, encoded_bits):
        if len(encoded_bits) % 7 != 0:
            raise ValueError("La longueur des bits encodés doit être un multiple de 7")
        decoded = []
        for i in range(0, len(encoded_bits), 7):
            block = encoded_bits[i:i+7]
            if len(block) == 7:
                decoded.extend(self.hamming_decode_bitblock(block))
        return decoded

    def get_coeff_indices(self, band_lower, band_upper, n, key):
        rng = np.random.RandomState(key)
        indices = rng.choice(np.arange(band_lower, band_upper), size=n, replace=False)
        return indices

    def _auto_segment_length(self, audio_len, bits_needed):
        # Cherche la plus petite puissance de 2 qui permet de caser bits_needed dans audio_len/segment_length
        for seglen in [512, 1024, 2048, 4096, 8192, 16384]:
            if (audio_len // seglen) >= bits_needed:
                return seglen
        # Si vraiment trop court, prend le max possible
        return max(128, audio_len // bits_needed)

    def embed_watermark(self, audio, watermark, segment_length=None, seed=None, modulation_strength=None):
        segment_length = segment_length or self.segment_length
        seed = seed or self.seed
        modulation_strength = modulation_strength or self.modulation_strength
        n_coeffs = self.n_coeffs

        watermark_bytes = watermark.encode('utf-8')
        crc = zlib.crc32(watermark_bytes).to_bytes(4, 'big')
        watermark_with_crc = watermark_bytes + crc
        wm_bits = []
        for byte in watermark_with_crc:
            for i in range(7, -1, -1):
                wm_bits.append(1 if (byte >> i) & 1 else 0)
        encoded_bits = self.hamming_encode_bitstring(wm_bits)
        rep_length = len(encoded_bits)
        num_segments = len(audio) // segment_length
        redundancy = num_segments // rep_length

        if redundancy < 1:
            # Watermark direct (sans CRC ni Hamming)
            wm_bits = []
            for byte in watermark_bytes:
                for i in range(7, -1, -1):
                    wm_bits.append(1 if (byte >> i) & 1 else 0)
            bits_needed = len(wm_bits)
            segment_length = self._auto_segment_length(len(audio), bits_needed)
            num_segments = len(audio) // segment_length
            if num_segments < bits_needed:
                raise ValueError("Le signal est trop court pour contenir le watermark, même sans correction d'erreur.")
            np.random.seed(seed)
            segment_indices = np.random.choice(np.arange(num_segments), size=bits_needed, replace=False)
            band_lower = int(segment_length * self.band_lower_pct / 100)
            band_upper = int(segment_length * self.band_upper_pct / 100)
            audio_watermarked = np.copy(audio)
            for bit_idx, (seg_idx, bit) in enumerate(zip(segment_indices, wm_bits)):
                start = seg_idx * segment_length
                end = start + segment_length
                segment = audio[start:end]
                segment = np.array(segment, dtype=np.float64)
                coeffs = dct(segment, norm='ortho')
                coeff_indices = self.get_coeff_indices(band_lower, band_upper, n_coeffs, bit_idx + seed)
                for idx in coeff_indices:
                    coeffs[idx] += modulation_strength * (1 if bit == 1 else -1)
                audio_watermarked[start:end] = idct(coeffs, norm='ortho').astype(np.float32)
            return audio_watermarked
        else:
            watermark_bits_full = encoded_bits * redundancy
            watermark_mod = [1 if bit == 1 else -1 for bit in watermark_bits_full]
            np.random.seed(seed)
            segment_indices = np.random.choice(np.arange(num_segments), size=len(watermark_mod), replace=False)
            band_lower = int(segment_length * self.band_lower_pct / 100)
            band_upper = int(segment_length * self.band_upper_pct / 100)
            audio_watermarked = np.copy(audio)
            for bit_idx, (seg_idx, bit) in enumerate(zip(segment_indices, watermark_mod)):
                start = seg_idx * segment_length
                end = start + segment_length
                segment = audio[start:end]
                segment = np.array(segment, dtype=np.float64)
                coeffs = dct(segment, norm='ortho')
                coeff_indices = self.get_coeff_indices(band_lower, band_upper, n_coeffs, bit_idx + seed)
                for idx in coeff_indices:
                    coeffs[idx] += modulation_strength * bit
                audio_watermarked[start:end] = idct(coeffs, norm='ortho').astype(np.float32)
            return audio_watermarked

    def extract_watermark(self, audio, watermark_message_length, segment_length=None, seed=None, modulation_strength=None):
        segment_length = segment_length or self.segment_length
        seed = seed or self.seed
        n_coeffs = self.n_coeffs

        message_bytes_length = watermark_message_length + 4
        bits_per_byte = 8
        total_data_bits = message_bytes_length * bits_per_byte
        hamming_blocks_needed = (total_data_bits + 3) // 4
        rep_length = hamming_blocks_needed * 7
        num_segments = len(audio) // segment_length
        redundancy = num_segments // rep_length

        if redundancy < 1:
            bits_needed = watermark_message_length * 8
            segment_length = self._auto_segment_length(len(audio), bits_needed)
            num_segments = len(audio) // segment_length
            if num_segments < bits_needed:
                raise ValueError("Le signal est trop court pour extraire le watermark.")
            np.random.seed(seed)
            segment_indices = np.random.choice(np.arange(num_segments), size=bits_needed, replace=False)
            band_lower = int(segment_length * self.band_lower_pct / 100)
            band_upper = int(segment_length * self.band_upper_pct / 100)
            bits = []
            for bit_idx, seg_idx in enumerate(segment_indices):
                start = seg_idx * segment_length
                end = start + segment_length
                segment = audio[start:end]
                segment = np.array(segment, dtype=np.float64)
                coeffs = dct(segment, norm='ortho')
                coeff_indices = self.get_coeff_indices(band_lower, band_upper, n_coeffs, bit_idx + seed)
                votes = [1 if coeffs[idx] >= 0 else -1 for idx in coeff_indices]
                bits.append(1 if np.sum(votes) >= 0 else 0)
            bytes_array = []
            for i in range(0, len(bits), 8):
                byte_bits = bits[i:i+8]
                if len(byte_bits) < 8:
                    break
                byte_val = 0
                for bit in byte_bits:
                    byte_val = (byte_val << 1) | bit
                bytes_array.append(byte_val)
            watermark_bytes = bytes(bytes_array)
            try:
                watermark_str = watermark_bytes.decode('utf-8', errors='replace')
            except UnicodeDecodeError:
                watermark_str = "Erreur de décodage (UTF-8, court)"
            return watermark_str
        else:
            total_bits = redundancy * rep_length
            np.random.seed(seed)
            segment_indices = np.random.choice(np.arange(num_segments), size=total_bits, replace=False)
            band_lower = int(segment_length * self.band_lower_pct / 100)
            band_upper = int(segment_length * self.band_upper_pct / 100)
            extracted_bits = []
            for bit_idx, seg_idx in enumerate(segment_indices):
                start = seg_idx * segment_length
                end = start + segment_length
                segment = audio[start:end]
                segment = np.array(segment, dtype=np.float64)
                coeffs = dct(segment, norm='ortho')
                coeff_indices = self.get_coeff_indices(band_lower, band_upper, n_coeffs, bit_idx + seed)
                votes = [1 if coeffs[idx] >= 0 else -1 for idx in coeff_indices]
                extracted_bits.append(1 if np.sum(votes) >= 0 else 0)
            arr = np.array(extracted_bits).reshape((redundancy, rep_length))
            final_bits = []
            for col in range(rep_length):
                final_bits.append(1 if np.sum(arr[:, col]) >= (redundancy / 2.0) else 0)
            decoded_bits = self.hamming_decode_bitstring(final_bits)
            decoded_bits = decoded_bits[:total_data_bits]
            bytes_array = []
            for i in range(0, len(decoded_bits), 8):
                byte_bits = decoded_bits[i:i+8]
                if len(byte_bits) < 8: break
                byte_val = 0
                for bit in byte_bits:
                    byte_val = (byte_val << 1) | bit
                bytes_array.append(byte_val)
            watermark_bytes = bytes(bytes_array)
            if len(watermark_bytes) < 4:
                raise ValueError("Watermark décodé trop court.")
            message = watermark_bytes[:-4]
            crc_extracted = watermark_bytes[-4:]
            crc_calculated = zlib.crc32(message).to_bytes(4, 'big')
            try:
                watermark_str = message.decode('utf-8')
            except UnicodeDecodeError:
                watermark_str = "Erreur de décodage (UTF-8)"
            if crc_extracted != crc_calculated:
                print("Attention : CRC non vérifié, le watermark extrait peut être incorrect.")
            else:
                print("CRC vérifié avec succès.")
            return watermark_str

    def embed_watermark_dwt_dct(self, audio, watermark, segment_length=None, seed=None, modulation_strength=None, dwt_level=None, dwt_wavelet=None, dwt_coeff_type=None):
        segment_length = segment_length or self.segment_length
        seed = seed or self.seed
        modulation_strength = modulation_strength or self.modulation_strength
        n_coeffs = self.n_coeffs
        dwt_level = dwt_level if dwt_level is not None else self.dwt_level
        dwt_wavelet = dwt_wavelet if dwt_wavelet is not None else self.dwt_wavelet
        dwt_coeff_type = dwt_coeff_type if dwt_coeff_type is not None else self.dwt_coeff_type

        watermark_bytes = watermark.encode('utf-8')
        crc = zlib.crc32(watermark_bytes).to_bytes(4, 'big')
        watermark_with_crc = watermark_bytes + crc
        wm_bits = []
        for byte in watermark_with_crc:
            for i in range(7, -1, -1):
                wm_bits.append(1 if (byte >> i) & 1 else 0)
        encoded_bits = self.hamming_encode_bitstring(wm_bits)
        rep_length = len(encoded_bits)
        num_segments = len(audio) // segment_length
        redundancy = num_segments // rep_length

        if redundancy < 1:
            wm_bits = []
            for byte in watermark_bytes:
                for i in range(7, -1, -1):
                    wm_bits.append(1 if (byte >> i) & 1 else 0)
            bits_needed = len(wm_bits)
            segment_length = self._auto_segment_length(len(audio), bits_needed)
            num_segments = len(audio) // segment_length
            if num_segments < bits_needed:
                raise ValueError("Le signal est trop court pour contenir le watermark, même sans correction d'erreur.")
            np.random.seed(seed)
            segment_indices = np.random.choice(np.arange(num_segments), size=bits_needed, replace=False)
            audio_watermarked = np.copy(audio)
            for bit_idx, (seg_idx, bit) in enumerate(zip(segment_indices, wm_bits)):
                start = seg_idx * segment_length
                end = start + segment_length
                segment = audio[start:end]
                segment = np.array(segment, dtype=np.float64)
                coeffs = pywt.wavedec(segment, dwt_wavelet, level=dwt_level)
                if dwt_coeff_type == 'cA':
                    c = coeffs[0]
                else:
                    c = coeffs[1]
                idx_low = int(len(c) * self.band_lower_pct / 100)
                idx_up = int(len(c) * self.band_upper_pct / 100)
                coeff_indices = self.get_coeff_indices(idx_low, idx_up, n_coeffs, bit_idx + seed + 123)
                c_mod = dct(c, norm='ortho')
                for idx in coeff_indices:
                    c_mod[idx] += modulation_strength * (1 if bit == 1 else -1)
                c = idct(c_mod, norm='ortho')
                if dwt_coeff_type == 'cA':
                    coeffs[0] = c
                else:
                    coeffs[1] = c
                segment_mod = pywt.waverec(coeffs, dwt_wavelet)
                segment_mod = segment_mod[:segment_length]
                audio_watermarked[start:end] = segment_mod.astype(np.float32)
            return audio_watermarked
        else:
            watermark_bits_full = encoded_bits * redundancy
            watermark_mod = [1 if bit == 1 else -1 for bit in watermark_bits_full]
            np.random.seed(seed)
            segment_indices = np.random.choice(np.arange(num_segments), size=len(watermark_mod), replace=False)
            audio_watermarked = np.copy(audio)
            for bit_idx, (seg_idx, bit) in enumerate(zip(segment_indices, watermark_mod)):
                start = seg_idx * segment_length
                end = start + segment_length
                segment = audio[start:end]
                segment = np.array(segment, dtype=np.float64)
                coeffs = pywt.wavedec(segment, dwt_wavelet, level=dwt_level)
                if dwt_coeff_type == 'cA':
                    c = coeffs[0]
                else:
                    c = coeffs[1]
                idx_low = int(len(c) * self.band_lower_pct / 100)
                idx_up = int(len(c) * self.band_upper_pct / 100)
                coeff_indices = self.get_coeff_indices(idx_low, idx_up, n_coeffs, bit_idx + seed + 123)
                c_mod = dct(c, norm='ortho')
                for idx in coeff_indices:
                    c_mod[idx] += modulation_strength * bit
                c = idct(c_mod, norm='ortho')
                if dwt_coeff_type == 'cA':
                    coeffs[0] = c
                else:
                    coeffs[1] = c
                segment_mod = pywt.waverec(coeffs, dwt_wavelet)
                segment_mod = segment_mod[:segment_length]
                audio_watermarked[start:end] = segment_mod.astype(np.float32)
            return audio_watermarked

    def extract_watermark_dwt_dct(self, audio, watermark_message_length, segment_length=None, seed=None, modulation_strength=None, dwt_level=None, dwt_wavelet=None, dwt_coeff_type=None):
        segment_length = segment_length or self.segment_length
        seed = seed or self.seed
        n_coeffs = self.n_coeffs
        dwt_level = dwt_level if dwt_level is not None else self.dwt_level
        dwt_wavelet = dwt_wavelet if dwt_wavelet is not None else self.dwt_wavelet
        dwt_coeff_type = dwt_coeff_type if dwt_coeff_type is not None else self.dwt_coeff_type

        message_bytes_length = watermark_message_length + 4
        bits_per_byte = 8
        total_data_bits = message_bytes_length * bits_per_byte
        hamming_blocks_needed = (total_data_bits + 3) // 4
        rep_length = hamming_blocks_needed * 7
        num_segments = len(audio) // segment_length
        redundancy = num_segments // rep_length

        if redundancy < 1:
            bits_needed = watermark_message_length * 8
            segment_length = self._auto_segment_length(len(audio), bits_needed)
            num_segments = len(audio) // segment_length
            if num_segments < bits_needed:
                raise ValueError("Le signal est trop court pour extraire le watermark.")
            np.random.seed(seed)
            segment_indices = np.random.choice(np.arange(num_segments), size=bits_needed, replace=False)
            bits = []
            for bit_idx, seg_idx in enumerate(segment_indices):
                start = seg_idx * segment_length
                end = start + segment_length
                segment = audio[start:end]
                segment = np.array(segment, dtype=np.float64)
                coeffs = pywt.wavedec(segment, dwt_wavelet, level=dwt_level)
                if dwt_coeff_type == 'cA':
                    c = coeffs[0]
                else:
                    c = coeffs[1]
                idx_low = int(len(c) * self.band_lower_pct / 100)
                idx_up = int(len(c) * self.band_upper_pct / 100)
                coeff_indices = self.get_coeff_indices(idx_low, idx_up, n_coeffs, bit_idx + seed + 123)
                c_mod = dct(c, norm='ortho')
                votes = [1 if c_mod[idx] >= 0 else -1 for idx in coeff_indices]
                bits.append(1 if np.sum(votes) >= 0 else 0)
            bytes_array = []
            for i in range(0, len(bits), 8):
                byte_bits = bits[i:i+8]
                if len(byte_bits) < 8:
                    break
                byte_val = 0
                for bit in byte_bits:
                    byte_val = (byte_val << 1) | bit
                bytes_array.append(byte_val)
            watermark_bytes = bytes(bytes_array)
            try:
                watermark_str = watermark_bytes.decode('utf-8', errors='replace')
            except UnicodeDecodeError:
                watermark_str = "Erreur de décodage (UTF-8, court)"
            return watermark_str
        else:
            total_bits = redundancy * rep_length
            np.random.seed(seed)
            segment_indices = np.random.choice(np.arange(num_segments), size=total_bits, replace=False)
            extracted_bits = []
            for bit_idx, seg_idx in enumerate(segment_indices):
                start = seg_idx * segment_length
                end = start + segment_length
                segment = audio[start:end]
                segment = np.array(segment, dtype=np.float64)
                coeffs = pywt.wavedec(segment, dwt_wavelet, level=dwt_level)
                if dwt_coeff_type == 'cA':
                    c = coeffs[0]
                else:
                    c = coeffs[1]
                idx_low = int(len(c) * self.band_lower_pct / 100)
                idx_up = int(len(c) * self.band_upper_pct / 100)
                coeff_indices = self.get_coeff_indices(idx_low, idx_up, n_coeffs, bit_idx + seed + 123)
                c_mod = dct(c, norm='ortho')
                votes = [1 if c_mod[idx] >= 0 else -1 for idx in coeff_indices]
                extracted_bits.append(1 if np.sum(votes) >= 0 else 0)
            arr = np.array(extracted_bits).reshape((redundancy, rep_length))
            final_bits = []
            for col in range(rep_length):
                final_bits.append(1 if np.sum(arr[:, col]) >= (redundancy / 2.0) else 0)
            decoded_bits = self.hamming_decode_bitstring(final_bits)
            decoded_bits = decoded_bits[:total_data_bits]
            bytes_array = []
            for i in range(0, len(decoded_bits), 8):
                byte_bits = decoded_bits[i:i+8]
                if len(byte_bits) < 8: break
                byte_val = 0
                for bit in byte_bits:
                    byte_val = (byte_val << 1) | bit
                bytes_array.append(byte_val)
            watermark_bytes = bytes(bytes_array)
            if len(watermark_bytes) < 4:
                raise ValueError("Watermark décodé trop court.")
            message = watermark_bytes[:-4]
            crc_extracted = watermark_bytes[-4:]
            crc_calculated = zlib.crc32(message).to_bytes(4, 'big')
            try:
                watermark_str = message.decode('utf-8')
            except UnicodeDecodeError:
                watermark_str = "Erreur de décodage (UTF-8)"
            if crc_extracted != crc_calculated:
                print("Attention : CRC non vérifié, le watermark extrait peut être incorrect.")
            else:
                print("CRC vérifié avec succès.")
            return watermark_str

    def embed_watermark_with_test(self, audio, watermark, segment_length=None, seed=None, modulation_strength=None, fmt="wav", method="DCT", dwt_level=None, dwt_wavelet=None, dwt_coeff_type=None):
        segment_length = segment_length or self.segment_length
        seed = seed or self.seed
        current_modulation = modulation_strength if modulation_strength is not None else self.modulation_strength
        max_modulation = 0.5
        watermark_fixed = watermark.ljust(80)[:80]
        sample_rate = 44100
        if isinstance(audio, tuple) and len(audio) >= 2:
            audio, sample_rate = audio[:2]
        embed_func = self.embed_watermark if method == "DCT" else self.embed_watermark_dwt_dct
        extract_func = self.extract_watermark if method == "DCT" else self.extract_watermark_dwt_dct

        while current_modulation <= max_modulation:
            print(f"Tentative avec modulation_strength = {current_modulation}")
            watermarked_audio = embed_func(
                audio, watermark_fixed, segment_length, seed, current_modulation,
                dwt_level, dwt_wavelet, dwt_coeff_type
            ) if method != "DCT" else embed_func(
                audio, watermark_fixed, segment_length, seed, current_modulation
            )
            audio_bytes = self.numpy_to_audio_bytes(watermarked_audio, sample_rate, fmt)
            test_audio, _ = self.audio_bytes_to_numpy(audio_bytes, fmt)
            try:
                extracted = extract_func(
                    test_audio, len(watermark_fixed), segment_length, seed, current_modulation,
                    dwt_level, dwt_wavelet, dwt_coeff_type
                ) if method != "DCT" else extract_func(
                    test_audio, len(watermark_fixed), segment_length, seed, current_modulation
                )
            except Exception as e:
                extracted = ""
            if extracted.strip() == watermark_fixed.strip():
                print(f"Watermark inséré avec succès avec modulation_strength = {current_modulation}")
                return watermarked_audio, current_modulation
            else:
                print(f"Échec avec modulation_strength = {current_modulation}, augmentation de 0.005")
                current_modulation += 0.005
        raise ValueError("Impossible d'insérer correctement le watermark dans les limites de modulation.")

    def pad_lossless(self, input_path, output_path, fmt):
        orig_size = os.path.getsize(input_path)
        new_size = os.path.getsize(output_path)
        if new_size >= orig_size:
            return
        diff = orig_size - new_size
        if fmt == "wav":
            with open(output_path, "ab") as f:
                f.write(b"\x00" * diff)
        elif fmt == "flac":
            try:
                f = FLAC(output_path)
                f["WATERMARK_PADDING"] = "x" * diff
                f.save()
            except Exception:
                with open(output_path, "ab") as f:
                    f.write(b"\x00" * diff)
        elif fmt == "aiff":
            try:
                aiff = AIFF(output_path)
                aiff["comment"] = [" " * diff]
                aiff.save()
            except Exception:
                with open(output_path, "ab") as f:
                    f.write(b"\x00" * diff)

# Module d'évaluation de qualité audio
class AudioQualityAnalyzer:
    def __init__(self):
        pass
        
    @staticmethod
    def calculate_snr(original, watermarked):
        """Calcule le Signal-to-Noise Ratio"""
        original = np.array(original, dtype=np.float64)
        watermarked = np.array(watermarked, dtype=np.float64)
        
        # Assurer que les signaux ont la même longueur
        min_length = min(len(original), len(watermarked))
        original = original[:min_length]
        watermarked = watermarked[:min_length]
        
        noise = original - watermarked
        signal_power = np.sum(original ** 2)
        noise_power = np.sum(noise ** 2)
        
        if noise_power == 0:
            return float('inf')
        
        snr = 10 * np.log10(signal_power / noise_power)
        return snr
    
    @staticmethod
    def calculate_psnr(original, watermarked):
        """Calcule le Peak Signal-to-Noise Ratio"""
        original = np.array(original, dtype=np.float64)
        watermarked = np.array(watermarked, dtype=np.float64)
        
        # Assurer que les signaux ont la même longueur
        min_length = min(len(original), len(watermarked))
        original = original[:min_length]
        watermarked = watermarked[:min_length]
        
        mse = np.mean((original - watermarked) ** 2)
        if mse == 0:
            return float('inf')
        
        max_signal = max(np.max(np.abs(original)), 1.0)
        psnr = 20 * np.log10(max_signal / np.sqrt(mse))
        return psnr
    
    @staticmethod
    def calculate_mse(original, watermarked):
        """Calcule le Mean Square Error"""
        original = np.array(original, dtype=np.float64)
        watermarked = np.array(watermarked, dtype=np.float64)
        
        # Assurer que les signaux ont la même longueur
        min_length = min(len(original), len(watermarked))
        original = original[:min_length]
        watermarked = watermarked[:min_length]
        
        mse = np.mean((original - watermarked) ** 2)
        return mse
    
    @staticmethod
    def calculate_ncc(original, watermarked):
        """Calcule la Normalized Cross-Correlation"""
        original = np.array(original, dtype=np.float64)
        watermarked = np.array(watermarked, dtype=np.float64)
        
        # Assurer que les signaux ont la même longueur
        min_length = min(len(original), len(watermarked))
        original = original[:min_length]
        watermarked = watermarked[:min_length]
        
        # Normaliser les signaux
        original = (original - np.mean(original)) / (np.std(original) + 1e-8)
        watermarked = (watermarked - np.mean(watermarked)) / (np.std(watermarked) + 1e-8)
        
        # Calculer la corrélation croisée normalisée
        ncc = np.sum(original * watermarked) / min_length
        return ncc

# Module d'attaques audio
class AudioAttacker:
    def __init__(self):
        pass
        
    @staticmethod
    def mp3_compression(audio, sample_rate, bitrate="128k"):
        """Applique une compression MP3 au signal audio"""
        # Convertir en int16 pour l'exportation
        audio_int16 = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
        
        # Créer un fichier temporaire
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp_mp3:
            mp3_path = tmp_mp3.name
        
        # Créer un AudioSegment et exporter en MP3
        audio_segment = AudioSegment(
            audio_int16.tobytes(),
            frame_rate=sample_rate,
            sample_width=2,
            channels=1
        )
        audio_segment.export(mp3_path, format="mp3", bitrate=bitrate)
        
        # Lire le fichier MP3 compressé
        mp3_segment = AudioSegment.from_mp3(mp3_path)
        compressed_audio = np.array(mp3_segment.get_array_of_samples()).astype(np.float32) / 32767.0
        
        # Nettoyer le fichier temporaire
        os.remove(mp3_path)
        
        return compressed_audio
    
    @staticmethod
    def aac_compression(audio, sample_rate, bitrate="128k"):
        """Applique une compression AAC au signal audio"""
        # Similaire à la compression MP3 mais avec le format AAC
        audio_int16 = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
        
        with tempfile.NamedTemporaryFile(suffix=".aac", delete=False) as tmp_aac:
            aac_path = tmp_aac.name
        
        audio_segment = AudioSegment(
            audio_int16.tobytes(),
            frame_rate=sample_rate,
            sample_width=2,
            channels=1
        )
        
        # Créer un fichier temporaire M4A (AAC)
        with tempfile.NamedTemporaryFile(suffix=".m4a", delete=False) as tmp_m4a:
            m4a_path = tmp_m4a.name
            
        audio_segment.export(m4a_path, format="ipod", bitrate=bitrate)
        
        compressed_segment = AudioSegment.from_file(m4a_path)
        compressed_audio = np.array(compressed_segment.get_array_of_samples()).astype(np.float32) / 32767.0
        
        os.remove(m4a_path)
        
        return compressed_audio
    
    @staticmethod
    def lowpass_filter(audio, sample_rate, cutoff_freq=4000):
        """Applique un filtre passe-bas"""
        b, a = signal.butter(6, cutoff_freq / (sample_rate / 2), 'lowpass')
        filtered_audio = signal.filtfilt(b, a, audio)
        return filtered_audio
    
    @staticmethod
    def highpass_filter(audio, sample_rate, cutoff_freq=500):
        """Applique un filtre passe-haut"""
        b, a = signal.butter(6, cutoff_freq / (sample_rate / 2), 'highpass')
        filtered_audio = signal.filtfilt(b, a, audio)
        return filtered_audio
    
    @staticmethod
    def bandpass_filter(audio, sample_rate, lowcut=500, highcut=4000):
        """Applique un filtre passe-bande"""
        b, a = signal.butter(6, [lowcut / (sample_rate / 2), highcut / (sample_rate / 2)], 'bandpass')
        filtered_audio = signal.filtfilt(b, a, audio)
        return filtered_audio
    
    @staticmethod
    def resample(audio, original_sr, target_sr):
        """Rééchantillonne le signal audio"""
        resampled_audio = librosa.resample(audio, orig_sr=original_sr, target_sr=target_sr)
        # Rééchantillonner à la fréquence d'origine pour comparaison
        resampled_audio = librosa.resample(resampled_audio, orig_sr=target_sr, target_sr=original_sr)
        
        # Ajuster la longueur pour qu'elle corresponde à l'original
        if len(resampled_audio) > len(audio):
            resampled_audio = resampled_audio[:len(audio)]
        else:
            padding = np.zeros(len(audio) - len(resampled_audio))
            resampled_audio = np.concatenate((resampled_audio, padding))
        
        return resampled_audio
    
    @staticmethod
    def crop_audio(audio, crop_percentage=0.1):
        """Supprime un pourcentage du signal audio et réajuste à la longueur originale"""
        length = len(audio)
        crop_size = int(length * crop_percentage)
        
        # Couper au début, au milieu ou à la fin (aléatoirement)
        position = np.random.choice(['start', 'middle', 'end'])
        
        if position == 'start':
            cropped_audio = np.concatenate((np.zeros(crop_size), audio[:-crop_size]))
        elif position == 'middle':
            mid_point = length // 2
            half_crop = crop_size // 2
            cropped_audio = np.concatenate((audio[:mid_point-half_crop], 
                                           np.zeros(crop_size), 
                                           audio[mid_point+half_crop:]))
            if len(cropped_audio) > length:
                cropped_audio = cropped_audio[:length]
        else:  # end
            cropped_audio = np.concatenate((audio[crop_size:], np.zeros(crop_size)))
        
        return cropped_audio
    
    @staticmethod
    def add_noise(audio, noise_level=0.005):
        """Ajoute du bruit blanc gaussien au signal audio"""
        noise = np.random.normal(0, noise_level, len(audio))
        noisy_audio = audio + noise
        return noisy_audio
    
    @staticmethod
    def time_shift(audio, shift_percentage=0.01):
        """Applique un décalage temporel au signal audio"""
        length = len(audio)
        shift_amount = int(length * shift_percentage)
        
        # Shift vers la droite ou la gauche (aléatoirement)
        direction = np.random.choice(['right', 'left'])
        
        if direction == 'right':
            shifted_audio = np.concatenate((np.zeros(shift_amount), audio[:-shift_amount]))
        else:  # left
            shifted_audio = np.concatenate((audio[shift_amount:], np.zeros(shift_amount)))
        
        return shifted_audio
    
    @staticmethod
    def combined_attack(audio, sample_rate, attack_types=None):
        """Applique une combinaison d'attaques"""
        if attack_types is None:
            # Par défaut, appliquer tous les types d'attaques
            attack_types = ['mp3', 'lowpass', 'noise', 'resample']
        
        attacked_audio = np.copy(audio)
        
        if 'mp3' in attack_types:
            attacked_audio = AudioAttacker.mp3_compression(attacked_audio, sample_rate, "128k")
        
        if 'lowpass' in attack_types:
            attacked_audio = AudioAttacker.lowpass_filter(attacked_audio, sample_rate, 4000)
        
        if 'highpass' in attack_types:
            attacked_audio = AudioAttacker.highpass_filter(attacked_audio, sample_rate, 500)
        
        if 'noise' in attack_types:
            attacked_audio = AudioAttacker.add_noise(attacked_audio, 0.005)
        
        if 'crop' in attack_types:
            attacked_audio = AudioAttacker.crop_audio(attacked_audio, 0.05)
        
        if 'resample' in attack_types:
            attacked_audio = AudioAttacker.resample(attacked_audio, sample_rate, sample_rate//2)
        
        if 'timeshift' in attack_types:
            attacked_audio = AudioAttacker.time_shift(attacked_audio, 0.01)
        
        return attacked_audio

class WatermarkComparisonApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Comparaison de Méthodes de Watermarking Audio (DCT vs DWT+DCT)")
        self.root.geometry("1200x800")
        self.root.minsize(1000, 700)
        
        # Initialiser les objets principaux
        self.watermarker = AudioWatermarker()
        self.quality_analyzer = AudioQualityAnalyzer()
        self.attacker = AudioAttacker()
        
        # Variables pour stocker les résultats
        self.results = {}
        self.selected_folder = None
        self.watermark_text = "WatermarkTest_" + datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Variables d'état
        self.processing = False
        self.processed_files = 0
        self.total_files = 0
        
        # Créer une structure principale à onglets
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill='both', expand=True, padx=10, pady=10)
        
        # Créer les onglets principaux
        self.setup_tab = ttk.Frame(self.notebook)
        self.results_tab = ttk.Frame(self.notebook)
        self.graphs_tab = ttk.Frame(self.notebook)
        self.report_tab = ttk.Frame(self.notebook)
        
        self.notebook.add(self.setup_tab, text="Configuration")
        self.notebook.add(self.results_tab, text="Résultats")
        self.notebook.add(self.graphs_tab, text="Graphiques")
        self.notebook.add(self.report_tab, text="Rapport")
        
        # Configurer les onglets
        self.setup_configuration_tab()
        self.setup_results_tab()
        self.setup_graphs_tab()
        self.setup_report_tab()
        
        # Créer une barre d'état et de progression
        self.status_frame = ttk.Frame(root)
        self.status_frame.pack(side=tk.BOTTOM, fill=tk.X)
        
        self.status_var = tk.StringVar(value="Prêt")
        self.status_label = ttk.Label(self.status_frame, textvariable=self.status_var, anchor=tk.W)
        self.status_label.pack(side=tk.LEFT, padx=10)
        
        self.progress = ttk.Progressbar(self.status_frame, orient=tk.HORIZONTAL, mode='determinate', length=300)
        self.progress.pack(side=tk.RIGHT, padx=10, pady=5)

    def setup_configuration_tab(self):
        # Frame pour la sélection du dossier
        folder_frame = ttk.LabelFrame(self.setup_tab, text="Sélection des fichiers audio")
        folder_frame.pack(fill=tk.X, padx=10, pady=10)
        
        self.folder_path_var = tk.StringVar()
        ttk.Label(folder_frame, text="Dossier de fichiers audio :").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        ttk.Entry(folder_frame, textvariable=self.folder_path_var, width=60).grid(row=0, column=1, padx=5, pady=5, sticky=tk.W+tk.E)
        ttk.Button(folder_frame, text="Parcourir", command=self.browse_folder).grid(row=0, column=2, padx=5, pady=5)
        
        # Frame pour les paramètres de watermarking
        watermark_frame = ttk.LabelFrame(self.setup_tab, text="Paramètres du Watermark")
        watermark_frame.pack(fill=tk.X, padx=10, pady=10)
        
        ttk.Label(watermark_frame, text="Texte du watermark :").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        self.watermark_text_var = tk.StringVar(value=self.watermark_text)
        ttk.Entry(watermark_frame, textvariable=self.watermark_text_var, width=60).grid(row=0, column=1, padx=5, pady=5, columnspan=2, sticky=tk.W+tk.E)
        
        # Frame pour les paramètres communs
        common_params_frame = ttk.LabelFrame(self.setup_tab, text="Paramètres communs")
        common_params_frame.pack(fill=tk.X, padx=10, pady=10)
        
        # Première ligne de paramètres
        ttk.Label(common_params_frame, text="Longueur de segment :").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        self.segment_length_var = tk.StringVar(value=str(self.watermarker.segment_length))
        ttk.Entry(common_params_frame, textvariable=self.segment_length_var, width=8).grid(row=0, column=1, padx=5, pady=5, sticky=tk.W)
        
        ttk.Label(common_params_frame, text="Graine aléatoire :").grid(row=0, column=2, padx=5, pady=5, sticky=tk.W)
        self.seed_var = tk.StringVar(value=str(self.watermarker.seed))
        ttk.Entry(common_params_frame, textvariable=self.seed_var, width=8).grid(row=0, column=3, padx=5, pady=5, sticky=tk.W)
        
        ttk.Label(common_params_frame, text="Force de modulation :").grid(row=0, column=4, padx=5, pady=5, sticky=tk.W)
        self.modulation_strength_var = tk.StringVar(value=str(self.watermarker.modulation_strength))
        ttk.Entry(common_params_frame, textvariable=self.modulation_strength_var, width=8).grid(row=0, column=5, padx=5, pady=5, sticky=tk.W)
        
        # Deuxième ligne de paramètres
        ttk.Label(common_params_frame, text="Bande inférieure (%) :").grid(row=1, column=0, padx=5, pady=5, sticky=tk.W)
        self.band_lower_pct_var = tk.StringVar(value=str(self.watermarker.band_lower_pct))
        ttk.Entry(common_params_frame, textvariable=self.band_lower_pct_var, width=8).grid(row=1, column=1, padx=5, pady=5, sticky=tk.W)
        
        ttk.Label(common_params_frame, text="Bande supérieure (%) :").grid(row=1, column=2, padx=5, pady=5, sticky=tk.W)
        self.band_upper_pct_var = tk.StringVar(value=str(self.watermarker.band_upper_pct))
        ttk.Entry(common_params_frame, textvariable=self.band_upper_pct_var, width=8).grid(row=1, column=3, padx=5, pady=5, sticky=tk.W)
        
        ttk.Label(common_params_frame, text="Coefficients par bit :").grid(row=1, column=4, padx=5, pady=5, sticky=tk.W)
        self.n_coeffs_var = tk.StringVar(value=str(self.watermarker.n_coeffs))
        ttk.Entry(common_params_frame, textvariable=self.n_coeffs_var, width=8).grid(row=1, column=5, padx=5, pady=5, sticky=tk.W)
        
        # Frame pour les paramètres DWT
        dwt_params_frame = ttk.LabelFrame(self.setup_tab, text="Paramètres DWT (pour la méthode hybride)")
        dwt_params_frame.pack(fill=tk.X, padx=10, pady=10)
        
        ttk.Label(dwt_params_frame, text="Niveau DWT :").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        self.dwt_level_var = tk.StringVar(value=str(self.watermarker.dwt_level))
        ttk.Entry(dwt_params_frame, textvariable=self.dwt_level_var, width=8).grid(row=0, column=1, padx=5, pady=5, sticky=tk.W)
        
        ttk.Label(dwt_params_frame, text="Type d'ondelette :").grid(row=0, column=2, padx=5, pady=5, sticky=tk.W)
        wavelet_list = [w for w in pywt.wavelist(kind='discrete') if not w.startswith('bior') and not w.startswith('rbio')]
        self.dwt_wavelet_var = tk.StringVar(value=self.watermarker.dwt_wavelet)
        ttk.Combobox(dwt_params_frame, textvariable=self.dwt_wavelet_var, values=wavelet_list, width=12, state='readonly').grid(row=0, column=3, padx=5, pady=5, sticky=tk.W)
        
        ttk.Label(dwt_params_frame, text="Type de coefficients :").grid(row=0, column=4, padx=5, pady=5, sticky=tk.W)
        self.dwt_coeff_type_var = tk.StringVar(value=self.watermarker.dwt_coeff_type)
        ttk.Combobox(dwt_params_frame, textvariable=self.dwt_coeff_type_var, values=['cA', 'cD'], width=6, state='readonly').grid(row=0, column=5, padx=5, pady=5, sticky=tk.W)
        
        # Frame pour les types d'attaques
        attacks_frame = ttk.LabelFrame(self.setup_tab, text="Types d'attaques à évaluer")
        attacks_frame.pack(fill=tk.X, padx=10, pady=10)
        
        # Variables pour les attaques
        self.attack_all_var = tk.BooleanVar(value=True)
        self.attack_mp3_var = tk.BooleanVar(value=False)
        self.attack_aac_var = tk.BooleanVar(value=False)
        self.attack_highpass_var = tk.BooleanVar(value=False)
        self.attack_resample_var = tk.BooleanVar(value=False)
        self.attack_noise_var = tk.BooleanVar(value=False)
        
        
        # Ajouter les checkboxes pour les attaques
        
        # Ajouter les checkboxes pour les attaques - Disposition optimisée
        ttk.Checkbutton(attacks_frame, text="Toutes les attaques", variable=self.attack_all_var,
                        command=self.toggle_all_attacks).grid(row=0, column=0, columnspan=3, padx=5, pady=5, sticky=tk.W)
        
        # Première ligne d'attaques spécifiques
        ttk.Checkbutton(attacks_frame, text="Compression MP3", variable=self.attack_mp3_var).grid(
            row=1, column=0, padx=25, pady=5, sticky=tk.W)
        ttk.Checkbutton(attacks_frame, text="Compression AAC", variable=self.attack_aac_var).grid(
            row=1, column=1, padx=5, pady=5, sticky=tk.W)
        ttk.Checkbutton(attacks_frame, text="Filtre passe-haut", variable=self.attack_highpass_var).grid(
            row=1, column=2, padx=5, pady=5, sticky=tk.W)
        
        # Deuxième ligne d'attaques spécifiques
        ttk.Checkbutton(attacks_frame, text="Rééchantillonnage", variable=self.attack_resample_var).grid(
            row=2, column=0, padx=25, pady=5, sticky=tk.W)
        ttk.Checkbutton(attacks_frame, text="Ajout de bruit", variable=self.attack_noise_var).grid(
            row=2, column=1, padx=5, pady=5, sticky=tk.W)
        button_frame = ttk.Frame(self.setup_tab)
        button_frame.pack(fill=tk.X, padx=10, pady=20)
        
        ttk.Button(button_frame, text="Lancer l'analyse comparative", command=self.start_analysis,
                  width=25).pack(side=tk.RIGHT, padx=10)
        ttk.Button(button_frame, text="Réinitialiser les paramètres", command=self.reset_params,
                  width=20).pack(side=tk.RIGHT, padx=10)

    def setup_results_tab(self):
        # Créer un onglet à deux panneaux
        paned_window = ttk.PanedWindow(self.results_tab, orient=tk.HORIZONTAL)
        paned_window.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Panneau gauche : arborescence des fichiers
        left_frame = ttk.Frame(paned_window)
        paned_window.add(left_frame, weight=1)
        
        ttk.Label(left_frame, text="Fichiers analysés :").pack(anchor=tk.W, padx=5, pady=5)
        
        # Créer un Treeview pour afficher la liste des fichiers
        self.file_tree = ttk.Treeview(left_frame, columns=("status"), show="tree headings")
        self.file_tree.heading("#0", text="Fichier")
        self.file_tree.heading("status", text="Statut")
        self.file_tree.column("#0", width=300)
        self.file_tree.column("status", width=100, anchor=tk.CENTER)
        self.file_tree.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Associer un événement de sélection
        self.file_tree.bind("<<TreeviewSelect>>", self.on_file_select)
        
        # Panneau droit : résultats du fichier sélectionné
        right_frame = ttk.Frame(paned_window)
        paned_window.add(right_frame, weight=2)
        
        # Notebook pour les différentes vues de résultats
        self.results_notebook = ttk.Notebook(right_frame)
        self.results_notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Onglet des métriques de qualité
        self.quality_frame = ttk.Frame(self.results_notebook)
        self.results_notebook.add(self.quality_frame, text="Métriques de qualité")
        
        # Tableau des métriques
        ttk.Label(self.quality_frame, text="Comparaison des métriques de qualité :").pack(anchor=tk.W, padx=5, pady=5)
        
        columns = ("metric", "dct_value", "dwt_dct_value", "difference", "better")
        self.metrics_table = ttk.Treeview(self.quality_frame, columns=columns, show="headings", height=5)
        
        self.metrics_table.heading("metric", text="Métrique")
        self.metrics_table.heading("dct_value", text="DCT")
        self.metrics_table.heading("dwt_dct_value", text="DWT+DCT")
        self.metrics_table.heading("difference", text="Différence")
        self.metrics_table.heading("better", text="Meilleure méthode")
        
        self.metrics_table.column("metric", width=100)
        self.metrics_table.column("dct_value", width=100, anchor=tk.CENTER)
        self.metrics_table.column("dwt_dct_value", width=100, anchor=tk.CENTER)
        self.metrics_table.column("difference", width=100, anchor=tk.CENTER)
        self.metrics_table.column("better", width=120, anchor=tk.CENTER)
        
        self.metrics_table.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Onglet des résultats de robustesse
        self.robustness_frame = ttk.Frame(self.results_notebook)
        self.results_notebook.add(self.robustness_frame, text="Résultats de robustesse")
        
        # Tableau des résultats de robustesse
        ttk.Label(self.robustness_frame, text="Résultats de robustesse aux attaques :").pack(anchor=tk.W, padx=5, pady=5)
        
        columns = ("attack", "dct_success", "dwt_dct_success", "better")
        self.robustness_table = ttk.Treeview(self.robustness_frame, columns=columns, show="headings", height=10)
        
        self.robustness_table.heading("attack", text="Type d'attaque")
        self.robustness_table.heading("dct_success", text="DCT (succès)")
        self.robustness_table.heading("dwt_dct_success", text="DWT+DCT (succès)")
        self.robustness_table.heading("better", text="Meilleure méthode")
        
        self.robustness_table.column("attack", width=150)
        self.robustness_table.column("dct_success", width=100, anchor=tk.CENTER)
        self.robustness_table.column("dwt_dct_success", width=100, anchor=tk.CENTER)
        self.robustness_table.column("better", width=120, anchor=tk.CENTER)
        
        self.robustness_table.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Onglet des détails complets
        self.details_frame = ttk.Frame(self.results_notebook)
        self.results_notebook.add(self.details_frame, text="Détails du fichier")
        
        # Zone de texte pour les détails
        self.details_text = scrolledtext.ScrolledText(self.details_frame, wrap=tk.WORD, height=20)
        self.details_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    def setup_graphs_tab(self):
        # Frame pour les contrôles
        control_frame = ttk.Frame(self.graphs_tab)
        control_frame.pack(fill=tk.X, padx=10, pady=5)
        
        # Sélection du type de graphique
        ttk.Label(control_frame, text="Type de graphique :").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        self.graph_type_var = tk.StringVar(value="quality")
        ttk.Combobox(control_frame, textvariable=self.graph_type_var, values=[
            "quality", "robustness", "comparison", "detailed_attack"
        ], width=15, state="readonly").grid(row=0, column=1, padx=5, pady=5)
        
        # Sélection du fichier à afficher
        ttk.Label(control_frame, text="Fichier :").grid(row=0, column=2, padx=5, pady=5, sticky=tk.W)
        self.graph_file_var = tk.StringVar()
        self.graph_file_combo = ttk.Combobox(control_frame, textvariable=self.graph_file_var, width=30, state="readonly")
        self.graph_file_combo.grid(row=0, column=3, padx=5, pady=5)
        
        # Sélection de l'attaque spécifique (pour detailed_attack)
        ttk.Label(control_frame, text="Attaque :").grid(row=0, column=4, padx=5, pady=5, sticky=tk.W)
        self.graph_attack_var = tk.StringVar()
        self.graph_attack_combo = ttk.Combobox(control_frame, textvariable=self.graph_attack_var, width=15, state="readonly")
        self.graph_attack_combo.grid(row=0, column=5, padx=5, pady=5)
        
        # Bouton pour générer le graphique
        ttk.Button(control_frame, text="Générer le graphique", command=self.generate_graph).grid(row=0, column=6, padx=10, pady=5)
        
        # Cadre pour le graphique
        self.graph_frame = ttk.Frame(self.graphs_tab)
        self.graph_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Canvas pour le graphique
        self.figure = plt.Figure(figsize=(10, 6), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.figure, self.graph_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def setup_report_tab(self):
        # Frame pour les contrôles
        control_frame = ttk.Frame(self.report_tab)
        control_frame.pack(fill=tk.X, padx=10, pady=5)
        
        # Bouton pour générer le rapport complet
        ttk.Button(control_frame, text="Générer un rapport complet", command=self.generate_full_report).pack(side=tk.RIGHT, padx=10, pady=5)
        
        # Zone de texte pour le rapport
        self.report_text = scrolledtext.ScrolledText(self.report_tab, wrap=tk.WORD)
        self.report_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    def browse_folder(self):
        folder_path = filedialog.askdirectory()
        if folder_path:
            self.folder_path_var.set(folder_path)
            self.selected_folder = folder_path
            
            # Mettre à jour la liste des fichiers audio dans le dossier
            self.update_file_list()

    def update_file_list(self):
        if not self.selected_folder:
            return
        
        # Effacer l'arborescence existante
        for item in self.file_tree.get_children():
            self.file_tree.delete(item)
        
        # Ajouter les fichiers audio au Treeview
        audio_files = []
        for root, _, files in os.walk(self.selected_folder):
            for file in files:
                if file.lower().endswith(('.wav', '.mp3', '.flac', '.aiff', '.ogg', '.m4a')):
                    rel_path = os.path.relpath(os.path.join(root, file), self.selected_folder)
                    audio_files.append(rel_path)
        
        for file in sorted(audio_files):
            self.file_tree.insert("", "end", text=file, values=("Non traité",))
        
        # Mettre à jour le combobox des fichiers pour les graphiques
        self.graph_file_combo['values'] = ["Tous les fichiers"] + sorted(audio_files)
        if audio_files:
            self.graph_file_var.set("Tous les fichiers")

    def toggle_all_attacks(self):
        """Active ou désactive toutes les attaques en fonction de l'état du checkbox 'Toutes les attaques'"""
        state = not self.attack_all_var.get()  # Inverser pour les checkboxes individuels
        
        self.attack_mp3_var.set(not state)
        self.attack_aac_var.set(not state)
        self.attack_highpass_var.set(not state)
        self.attack_resample_var.set(not state)
        self.attack_noise_var.set(not state)
        

    def reset_params(self):
        """Réinitialise tous les paramètres à leurs valeurs par défaut"""
        # Paramètres communs
        self.segment_length_var.set("2048")
        self.seed_var.set("42")
        self.modulation_strength_var.set("0.005")
        self.band_lower_pct_var.set("33")
        self.band_upper_pct_var.set("66")
        self.n_coeffs_var.set("5")
        
        # Paramètres DWT
        self.dwt_level_var.set("1")
        self.dwt_wavelet_var.set("haar")
        self.dwt_coeff_type_var.set("cA")
        
        # Types d'attaques
        self.attack_all_var.set(True)
        self.attack_mp3_var.set(False)
        self.attack_aac_var.set(False)
        self.attack_highpass_var.set(False)
        self.attack_resample_var.set(False)
        self.attack_noise_var.set(False)
     
        
        # Réinitialiser l'objet watermarker
        self.watermarker = AudioWatermarker()
        
        messagebox.showinfo("Réinitialisation", "Tous les paramètres ont été réinitialisés aux valeurs par défaut.")

    def apply_params(self):
        """Applique les paramètres de l'interface à l'objet watermarker"""
        try:
            self.watermarker.segment_length = int(self.segment_length_var.get())
            self.watermarker.seed = int(self.seed_var.get())
            self.watermarker.modulation_strength = float(self.modulation_strength_var.get())
            self.watermarker.band_lower_pct = float(self.band_lower_pct_var.get())
            self.watermarker.band_upper_pct = float(self.band_upper_pct_var.get())
            self.watermarker.n_coeffs = int(self.n_coeffs_var.get())
            self.watermarker.dwt_level = int(self.dwt_level_var.get())
            self.watermarker.dwt_wavelet = self.dwt_wavelet_var.get()
            self.watermarker.dwt_coeff_type = self.dwt_coeff_type_var.get()
            
            # Validation des paramètres
            if not (self.watermarker.segment_length > 0 and (self.watermarker.segment_length & (self.watermarker.segment_length - 1)) == 0):
                raise ValueError("La longueur de segment doit être une puissance de 2 positive")
            
            if not (0 <= self.watermarker.band_lower_pct < self.watermarker.band_upper_pct <= 100):
                raise ValueError("Les pourcentages de bande doivent être entre 0 et 100 et lower < upper")
            
            if not (1 <= self.watermarker.n_coeffs <= 10):
                raise ValueError("Le nombre de coefficients par bit doit être entre 1 et 10")
            
            if not (1 <= self.watermarker.dwt_level <= 5):
                raise ValueError("Le niveau DWT doit être entre 1 et 5")
            
            # Mettre à jour le texte du watermark
            self.watermark_text = self.watermark_text_var.get()
            if not self.watermark_text:
                self.watermark_text = "WatermarkTest_" + datetime.now().strftime("%Y%m%d_%H%M%S")
                self.watermark_text_var.set(self.watermark_text)
            
            return True
        except ValueError as e:
            messagebox.showerror("Erreur de paramètres", str(e))
            return False

    def get_selected_attacks(self):
        """Renvoie la liste des attaques sélectionnées"""
        attacks = []
        
        if self.attack_all_var.get():
            return ["mp3", "aac", "highpass", "resample", "noise"]
        
        if self.attack_mp3_var.get():
            attacks.append("mp3")
        if self.attack_aac_var.get():
            attacks.append("aac")
        if self.attack_highpass_var.get():
            attacks.append("highpass")
        if self.attack_resample_var.get():
            attacks.append("resample")
        if self.attack_noise_var.get():
            attacks.append("noise")
        
        
        return attacks

    def start_analysis(self):
        """Démarre l'analyse comparative des méthodes de watermarking"""
        if not self.selected_folder:
            messagebox.showerror("Erreur", "Veuillez sélectionner un dossier contenant des fichiers audio.")
            return
        
        # Vérifier et appliquer les paramètres
        if not self.apply_params():
            return
        
        # Obtenir les attaques sélectionnées
        selected_attacks = self.get_selected_attacks()
        if not selected_attacks:
            messagebox.showerror("Erreur", "Veuillez sélectionner au moins un type d'attaque.")
            return
        
        # Mettre à jour la liste des attaques pour les graphiques
        self.graph_attack_combo['values'] = ["Toutes les attaques"] + selected_attacks
        self.graph_attack_var.set("Toutes les attaques")
        
        # Confirmer avant de lancer l'analyse
        audio_files = []
        for root, _, files in os.walk(self.selected_folder):
            for file in files:
                if file.lower().endswith(('.wav', '.mp3', '.flac', '.aiff', '.ogg', '.m4a')):
                    audio_files.append(os.path.join(root, file))
        
        if not audio_files:
            messagebox.showerror("Erreur", "Aucun fichier audio trouvé dans le dossier sélectionné.")
            return
        
        response = messagebox.askyesno(
            "Confirmation",
            f"Vous allez analyser {len(audio_files)} fichiers audio avec {len(selected_attacks)} types d'attaques.\n\n"
            f"Cela peut prendre un certain temps. Voulez-vous continuer?"
        )
        
        if not response:
            return
        
        # Démarrer le traitement en arrière-plan
        self.processing = True
        self.processed_files = 0
        self.total_files = len(audio_files)
        self.progress['maximum'] = self.total_files
        self.progress['value'] = 0
        
        # Réinitialiser les résultats
        self.results = {}
        
        # Effacer les tables de résultats
        for item in self.metrics_table.get_children():
            self.metrics_table.delete(item)
        for item in self.robustness_table.get_children():
            self.robustness_table.delete(item)
        
        # Mettre à jour l'interface pour montrer que le traitement a commencé
        for item in self.file_tree.get_children():
            self.file_tree.item(item, values=("En attente",))
        
        # Lancer le thread de traitement
        threading.Thread(target=self.process_files, args=(audio_files, selected_attacks), daemon=True).start()

    def process_files(self, audio_files, attacks):
        """Traite tous les fichiers audio avec les deux méthodes de watermarking"""
        for file_path in audio_files:
            # Mettre à jour l'interface
            rel_path = os.path.relpath(file_path, self.selected_folder)
            self.update_file_status(rel_path, "En cours")
            self.status_var.set(f"Traitement de {rel_path}")
            
            try:
                # Traiter le fichier avec les deux méthodes
                file_results = self.process_single_file(file_path, attacks)
                
                # Stocker les résultats
                self.results[rel_path] = file_results
                
                # Mettre à jour l'interface
                self.update_file_status(rel_path, "Terminé")
            except Exception as e:
                print(f"Erreur lors du traitement de {rel_path}: {str(e)}")
                self.update_file_status(rel_path, "Erreur")
            
            # Mettre à jour la progression
            self.processed_files += 1
            self.root.after(0, lambda: self.progress.configure(value=self.processed_files))
            
        # Finaliser le traitement
        self.processing = False
        self.root.after(0, lambda: self.status_var.set(f"Analyse terminée. {self.processed_files}/{self.total_files} fichiers traités."))
        self.root.after(0, lambda: messagebox.showinfo("Analyse terminée", 
                                                       f"L'analyse est terminée.\n{self.processed_files}/{self.total_files} fichiers ont été traités avec succès."))
        
        # Générer le rapport global automatiquement
        self.root.after(0, self.generate_full_report)

    def process_single_file(self, file_path, attacks):
        """Traite un seul fichier audio avec les deux méthodes et renvoie les résultats"""
        # Charger le fichier audio
        try:
            audio, sample_rate, fmt = self.watermarker.audio_to_numpy(file_path)
        except Exception as e:
            raise ValueError(f"Erreur lors du chargement du fichier : {str(e)}")
        
        results = {
            "file_info": {
                "path": file_path,
                "format": fmt,
                "sample_rate": sample_rate,
                "duration": len(audio) / sample_rate,
                "size": os.path.getsize(file_path)
            },
            "parameters": {
                "watermark_text": self.watermark_text,
                "segment_length": self.watermarker.segment_length,
                "seed": self.watermarker.seed,
                "band_lower_pct": self.watermarker.band_lower_pct,
                "band_upper_pct": self.watermarker.band_upper_pct,
                "n_coeffs": self.watermarker.n_coeffs,
                "dwt_level": self.watermarker.dwt_level,
                "dwt_wavelet": self.watermarker.dwt_wavelet,
                "dwt_coeff_type": self.watermarker.dwt_coeff_type
            },
            "dct": {},
            "dwt_dct": {},
            "quality_metrics": {},
            "robustness_results": {}
        }
        
        # Appliquer le watermarking avec la méthode DCT
        try:
            watermarked_dct, mod_strength_dct = self.watermarker.embed_watermark_with_test(
                (audio, sample_rate),
                self.watermark_text,
                method="DCT",
                fmt=fmt
            )
            results["dct"]["modulation_strength"] = mod_strength_dct
        except Exception as e:
            raise ValueError(f"Erreur lors de l'insertion du watermark DCT : {str(e)}")
        
        # Appliquer le watermarking avec la méthode DWT+DCT
        try:
            watermarked_dwt_dct, mod_strength_dwt_dct = self.watermarker.embed_watermark_with_test(
                (audio, sample_rate),
                self.watermark_text,
                method="DWT+DCT",
                dwt_level=self.watermarker.dwt_level,
                dwt_wavelet=self.watermarker.dwt_wavelet,
                dwt_coeff_type=self.watermarker.dwt_coeff_type,
                fmt=fmt
            )
            results["dwt_dct"]["modulation_strength"] = mod_strength_dwt_dct
        except Exception as e:
            raise ValueError(f"Erreur lors de l'insertion du watermark DWT+DCT : {str(e)}")
        
        # Calculer les métriques de qualité
        results["quality_metrics"]["snr"] = {
            "dct": self.quality_analyzer.calculate_snr(audio, watermarked_dct),
            "dwt_dct": self.quality_analyzer.calculate_snr(audio, watermarked_dwt_dct)
        }
        
        results["quality_metrics"]["psnr"] = {
            "dct": self.quality_analyzer.calculate_psnr(audio, watermarked_dct),
            "dwt_dct": self.quality_analyzer.calculate_psnr(audio, watermarked_dwt_dct)
        }
        
        results["quality_metrics"]["mse"] = {
            "dct": self.quality_analyzer.calculate_mse(audio, watermarked_dct),
            "dwt_dct": self.quality_analyzer.calculate_mse(audio, watermarked_dwt_dct)
        }
        
        results["quality_metrics"]["ncc"] = {
            "dct": self.quality_analyzer.calculate_ncc(audio, watermarked_dct),
            "dwt_dct": self.quality_analyzer.calculate_ncc(audio, watermarked_dwt_dct)
        }
        
        # Tester la robustesse aux attaques
        for attack_type in attacks:
            results["robustness_results"][attack_type] = self.test_attack_robustness(
                audio, watermarked_dct, watermarked_dwt_dct, sample_rate, attack_type
            )
        
        return results

    def test_attack_robustness(self, original, watermarked_dct, watermarked_dwt_dct, sample_rate, attack_type):
        """Teste la robustesse des watermarks aux attaques spécifiées"""
        attack_result = {
            "attack_params": {},
            "dct": {
                "success": False,
                "extracted_text": "",
                "quality_metrics": {}
            },
            "dwt_dct": {
                "success": False,
                "extracted_text": "",
                "quality_metrics": {}
            }
        }
        
        # Appliquer l'attaque aux deux versions watermarkées
        try:
            if attack_type == "mp3":
                attacked_dct = self.attacker.mp3_compression(watermarked_dct, sample_rate, "128k")
                attacked_dwt_dct = self.attacker.mp3_compression(watermarked_dwt_dct, sample_rate, "128k")
                attack_result["attack_params"]["bitrate"] = "128k"
            
            elif attack_type == "aac":
                attacked_dct = self.attacker.aac_compression(watermarked_dct, sample_rate, "128k")
                attacked_dwt_dct = self.attacker.aac_compression(watermarked_dwt_dct, sample_rate, "128k")
                attack_result["attack_params"]["bitrate"] = "128k"
            
            
            elif attack_type == "highpass":
                cutoff = 500
                attacked_dct = self.attacker.highpass_filter(watermarked_dct, sample_rate, cutoff)
                attacked_dwt_dct = self.attacker.highpass_filter(watermarked_dwt_dct, sample_rate, cutoff)
                attack_result["attack_params"]["cutoff_freq"] = cutoff
            

            
            elif attack_type == "resample":
                target_sr = sample_rate // 2
                attacked_dct = self.attacker.resample(watermarked_dct, sample_rate, target_sr)
                attacked_dwt_dct = self.attacker.resample(watermarked_dwt_dct, sample_rate, target_sr)
                attack_result["attack_params"]["target_sample_rate"] = target_sr
            
            
            elif attack_type == "noise":
                noise_level = 0.005
                attacked_dct = self.attacker.add_noise(watermarked_dct, noise_level)
                attacked_dwt_dct = self.attacker.add_noise(watermarked_dwt_dct, noise_level)
                attack_result["attack_params"]["noise_level"] = noise_level
            
            
            else:
                raise ValueError(f"Type d'attaque inconnu: {attack_type}")
            
            # Extraire les watermarks des signaux attaqués
            try:
                extracted_dct = self.watermarker.extract_watermark(
                    attacked_dct,
                    len(self.watermark_text),
                    modulation_strength=self.watermarker.modulation_strength
                )
                attack_result["dct"]["extracted_text"] = extracted_dct
                attack_result["dct"]["success"] = (extracted_dct.strip() == self.watermark_text.strip())
            except Exception as e:
                attack_result["dct"]["error"] = str(e)
            
            try:
                extracted_dwt_dct = self.watermarker.extract_watermark_dwt_dct(
                    attacked_dwt_dct,
                    len(self.watermark_text),
                    modulation_strength=self.watermarker.modulation_strength,
                    dwt_level=self.watermarker.dwt_level,
                    dwt_wavelet=self.watermarker.dwt_wavelet,
                    dwt_coeff_type=self.watermarker.dwt_coeff_type
                )
                attack_result["dwt_dct"]["extracted_text"] = extracted_dwt_dct
                attack_result["dwt_dct"]["success"] = (extracted_dwt_dct.strip() == self.watermark_text.strip())
            except Exception as e:
                attack_result["dwt_dct"]["error"] = str(e)
            
            # Calculer les métriques de qualité par rapport à l'original
            attack_result["dct"]["quality_metrics"] = {
                "snr": self.quality_analyzer.calculate_snr(original, attacked_dct),
                "psnr": self.quality_analyzer.calculate_psnr(original, attacked_dct),
                "mse": self.quality_analyzer.calculate_mse(original, attacked_dct),
                "ncc": self.quality_analyzer.calculate_ncc(original, attacked_dct)
            }
            
            attack_result["dwt_dct"]["quality_metrics"] = {
                "snr": self.quality_analyzer.calculate_snr(original, attacked_dwt_dct),
                "psnr": self.quality_analyzer.calculate_psnr(original, attacked_dwt_dct),
                "mse": self.quality_analyzer.calculate_mse(original, attacked_dwt_dct),
                "ncc": self.quality_analyzer.calculate_ncc(original, attacked_dwt_dct)
            }
            
        except Exception as e:
            attack_result["error"] = str(e)
        
        return attack_result

    def update_file_status(self, file_path, status):
        """Met à jour le statut d'un fichier dans l'arborescence"""
        for item in self.file_tree.get_children():
            if self.file_tree.item(item)["text"] == file_path:
                self.file_tree.item(item, values=(status,))
                break

    def on_file_select(self, event):
        """Gère la sélection d'un fichier dans l'arborescence"""
        selected_items = self.file_tree.selection()
        if not selected_items:
            return
        
        item = selected_items[0]
        file_path = self.file_tree.item(item)["text"]
        
        # Vérifier si le fichier a été traité
        if file_path not in self.results:
            self.clear_results_display()
            self.details_text.insert(tk.END, f"Le fichier {file_path} n'a pas encore été traité.")
            return
        
        # Afficher les résultats du fichier sélectionné
        self.display_file_results(file_path)

    def clear_results_display(self):
        """Efface les affichages de résultats"""
        # Effacer les tableaux
        for item in self.metrics_table.get_children():
            self.metrics_table.delete(item)
        
        for item in self.robustness_table.get_children():
            self.robustness_table.delete(item)
        
        # Effacer les détails
        self.details_text.delete(1.0, tk.END)

    def display_file_results(self, file_path):
        """Affiche les résultats détaillés pour un fichier sélectionné"""
        if file_path not in self.results:
            return
        
        # Récupérer les résultats
        results = self.results[file_path]
        
        # Effacer les affichages existants
        self.clear_results_display()
        
        # Afficher les métriques de qualité
        quality_metrics = results["quality_metrics"]
        
        # SNR
        snr_dct = quality_metrics["snr"]["dct"]
        snr_dwt_dct = quality_metrics["snr"]["dwt_dct"]
        snr_diff = snr_dwt_dct - snr_dct
        snr_better = "DWT+DCT" if snr_dwt_dct > snr_dct else "DCT" if snr_dct > snr_dwt_dct else "Égal"
        
        self.metrics_table.insert("", "end", values=(
            "SNR (dB)",
            f"{snr_dct:.2f}",
            f"{snr_dwt_dct:.2f}",
            f"{snr_diff:+.2f}",
            snr_better
        ))
        
        # PSNR
        psnr_dct = quality_metrics["psnr"]["dct"]
        psnr_dwt_dct = quality_metrics["psnr"]["dwt_dct"]
        psnr_diff = psnr_dwt_dct - psnr_dct
        psnr_better = "DWT+DCT" if psnr_dwt_dct > psnr_dct else "DCT" if psnr_dct > psnr_dwt_dct else "Égal"
        
        self.metrics_table.insert("", "end", values=(
            "PSNR (dB)",
            f"{psnr_dct:.2f}",
            f"{psnr_dwt_dct:.2f}",
            f"{psnr_diff:+.2f}",
            psnr_better
        ))
        
        # MSE (lower is better)
        mse_dct = quality_metrics["mse"]["dct"]
        mse_dwt_dct = quality_metrics["mse"]["dwt_dct"]
        mse_diff = mse_dwt_dct - mse_dct
        mse_better = "DCT" if mse_dct < mse_dwt_dct else "DWT+DCT" if mse_dwt_dct < mse_dct else "Égal"
        
        self.metrics_table.insert("", "end", values=(
            "MSE",
            f"{mse_dct:.6f}",
            f"{mse_dwt_dct:.6f}",
            f"{mse_diff:+.6f}",
            mse_better
        ))
        
        # NCC (higher is better)
        ncc_dct = quality_metrics["ncc"]["dct"]
        ncc_dwt_dct = quality_metrics["ncc"]["dwt_dct"]
        ncc_diff = ncc_dwt_dct - ncc_dct
        ncc_better = "DWT+DCT" if ncc_dwt_dct > ncc_dct else "DCT" if ncc_dct > ncc_dwt_dct else "Égal"
        
        self.metrics_table.insert("", "end", values=(
            "NCC",
            f"{ncc_dct:.4f}",
            f"{ncc_dwt_dct:.4f}",
            f"{ncc_diff:+.4f}",
            ncc_better
        ))
        
        # Afficher les résultats de robustesse
        robustness_results = results["robustness_results"]
        
        for attack_type, attack_result in robustness_results.items():
            dct_success = attack_result["dct"]["success"]
            dwt_dct_success = attack_result["dwt_dct"]["success"]
            
            better_method = "Égal"
            if dct_success and not dwt_dct_success:
                better_method = "DCT"
            elif dwt_dct_success and not dct_success:
                better_method = "DWT+DCT"
            elif dct_success and dwt_dct_success:
                # Si les deux méthodes fonctionnent, vérifier les métriques de qualité
                dct_snr = attack_result["dct"]["quality_metrics"]["snr"]
                dwt_dct_snr = attack_result["dwt_dct"]["quality_metrics"]["snr"]
                better_method = "DWT+DCT" if dwt_dct_snr > dct_snr else "DCT" if dct_snr > dwt_dct_snr else "Égal"
            
            self.robustness_table.insert("", "end", values=(
                attack_type.capitalize(),
                "Oui" if dct_success else "Non",
                "Oui" if dwt_dct_success else "Non",
                better_method
            ))
        
        # Afficher les détails complets
        self.display_detailed_results(file_path, results)

    def display_detailed_results(self, file_path, results):
        """Affiche les détails complets des résultats pour un fichier"""
        file_info = results["file_info"]
        parameters = results["parameters"]
        
        # En-tête
        self.details_text.insert(tk.END, f"DÉTAILS DU FICHIER: {file_path}\n", "header")
        self.details_text.insert(tk.END, "=" * 80 + "\n\n")
        
        # Informations sur le fichier
        self.details_text.insert(tk.END, "INFORMATIONS SUR LE FICHIER\n", "section")
        self.details_text.insert(tk.END, "-" * 40 + "\n")
        self.details_text.insert(tk.END, f"Format: {file_info['format']}\n")
        self.details_text.insert(tk.END, f"Taux d'échantillonnage: {file_info['sample_rate']} Hz\n")
        self.details_text.insert(tk.END, f"Durée: {file_info['duration']:.2f} secondes\n")
        self.details_text.insert(tk.END, f"Taille: {file_info['size'] / 1024:.2f} Ko\n\n")
        
        # Paramètres du watermark
        self.details_text.insert(tk.END, "PARAMÈTRES DU WATERMARK\n", "section")
        self.details_text.insert(tk.END, "-" * 40 + "\n")
        self.details_text.insert(tk.END, f"Texte du watermark: {parameters['watermark_text']}\n")
        self.details_text.insert(tk.END, f"Longueur de segment: {parameters['segment_length']}\n")
        self.details_text.insert(tk.END, f"Graine aléatoire: {parameters['seed']}\n")
        self.details_text.insert(tk.END, f"Bande de fréquence: {parameters['band_lower_pct']}% - {parameters['band_upper_pct']}%\n")
        self.details_text.insert(tk.END, f"Nombre de coefficients par bit: {parameters['n_coeffs']}\n\n")
        
        # Paramètres DWT pour la méthode hybride
        self.details_text.insert(tk.END, "PARAMÈTRES DWT (pour la méthode hybride)\n", "section")
        self.details_text.insert(tk.END, "-" * 40 + "\n")
        self.details_text.insert(tk.END, f"Niveau DWT: {parameters['dwt_level']}\n")
        self.details_text.insert(tk.END, f"Type d'ondelette: {parameters['dwt_wavelet']}\n")
        self.details_text.insert(tk.END, f"Type de coefficients: {parameters['dwt_coeff_type']}\n\n")
        
        # Forces de modulation obtenues
        self.details_text.insert(tk.END, "FORCES DE MODULATION\n", "section")
        self.details_text.insert(tk.END, "-" * 40 + "\n")
        self.details_text.insert(tk.END, f"Méthode DCT: {results['dct']['modulation_strength']:.6f}\n")
        self.details_text.insert(tk.END, f"Méthode DWT+DCT: {results['dwt_dct']['modulation_strength']:.6f}\n\n")
        
        # Métriques de qualité
        quality_metrics = results["quality_metrics"]
        self.details_text.insert(tk.END, "MÉTRIQUES DE QUALITÉ\n", "section")
        self.details_text.insert(tk.END, "-" * 40 + "\n")
        
        # Tableau formaté pour les métriques
        self.details_text.insert(tk.END, f"{'Métrique':<15} {'DCT':<15} {'DWT+DCT':<15} {'Différence':<15} {'Meilleure':<10}\n")
        self.details_text.insert(tk.END, "-" * 70 + "\n")
        
        # SNR
        snr_dct = quality_metrics["snr"]["dct"]
        snr_dwt_dct = quality_metrics["snr"]["dwt_dct"]
        snr_diff = snr_dwt_dct - snr_dct
        snr_better = "DWT+DCT" if snr_dwt_dct > snr_dct else "DCT" if snr_dct > snr_dwt_dct else "Égal"
        self.details_text.insert(tk.END, f"{'SNR (dB)':<15} {snr_dct:<15.2f} {snr_dwt_dct:<15.2f} {snr_diff:+<15.2f} {snr_better:<10}\n")
        
        # PSNR
        psnr_dct = quality_metrics["psnr"]["dct"]
        psnr_dwt_dct = quality_metrics["psnr"]["dwt_dct"]
        psnr_diff = psnr_dwt_dct - psnr_dct
        psnr_better = "DWT+DCT" if psnr_dwt_dct > psnr_dct else "DCT" if psnr_dct > psnr_dwt_dct else "Égal"
        self.details_text.insert(tk.END, f"{'PSNR (dB)':<15} {psnr_dct:<15.2f} {psnr_dwt_dct:<15.2f} {psnr_diff:+<15.2f} {psnr_better:<10}\n")
        
        # MSE
        mse_dct = quality_metrics["mse"]["dct"]
        mse_dwt_dct = quality_metrics["mse"]["dwt_dct"]
        mse_diff = mse_dwt_dct - mse_dct
        mse_better = "DCT" if mse_dct < mse_dwt_dct else "DWT+DCT" if mse_dwt_dct < mse_dct else "Égal"
        self.details_text.insert(tk.END, f"{'MSE':<15} {mse_dct:<15.6f} {mse_dwt_dct:<15.6f} {mse_diff:+<15.6f} {mse_better:<10}\n")
        
        # NCC
        ncc_dct = quality_metrics["ncc"]["dct"]
        ncc_dwt_dct = quality_metrics["ncc"]["dwt_dct"]
        ncc_diff = ncc_dwt_dct - ncc_dct
        ncc_better = "DWT+DCT" if ncc_dwt_dct > ncc_dct else "DCT" if ncc_dct > ncc_dwt_dct else "Égal"
        self.details_text.insert(tk.END, f"{'NCC':<15} {ncc_dct:<15.4f} {ncc_dwt_dct:<15.4f} {ncc_diff:+<15.4f} {ncc_better:<10}\n\n")
        
        # Résultats de robustesse
        robustness_results = results["robustness_results"]
        self.details_text.insert(tk.END, "RÉSULTATS DE ROBUSTESSE\n", "section")
        self.details_text.insert(tk.END, "-" * 40 + "\n")
        
        for attack_type, attack_result in robustness_results.items():
            self.details_text.insert(tk.END, f"Attaque: {attack_type.upper()}\n", "subsection")
            
            # Paramètres de l'attaque
            self.details_text.insert(tk.END, "Paramètres de l'attaque:\n")
            for param, value in attack_result["attack_params"].items():
                self.details_text.insert(tk.END, f"  - {param}: {value}\n")
            
            # Résultats DCT
            self.details_text.insert(tk.END, "\nMéthode DCT:\n")
            self.details_text.insert(tk.END, f"  - Succès: {'Oui' if attack_result['dct']['success'] else 'Non'}\n")
            
            if "error" in attack_result["dct"]:
                self.details_text.insert(tk.END, f"  - Erreur: {attack_result['dct']['error']}\n")
            else:
                self.details_text.insert(tk.END, f"  - Texte extrait: {attack_result['dct']['extracted_text']}\n")
                
                # Métriques de qualité après attaque (DCT)
                self.details_text.insert(tk.END, "  - Métriques de qualité après attaque:\n")
                self.details_text.insert(tk.END, f"    - SNR: {attack_result['dct']['quality_metrics']['snr']:.2f} dB\n")
                self.details_text.insert(tk.END, f"    - PSNR: {attack_result['dct']['quality_metrics']['psnr']:.2f} dB\n")
                self.details_text.insert(tk.END, f"    - MSE: {attack_result['dct']['quality_metrics']['mse']:.6f}\n")
                self.details_text.insert(tk.END, f"    - NCC: {attack_result['dct']['quality_metrics']['ncc']:.4f}\n")
            
            # Résultats DWT+DCT
            self.details_text.insert(tk.END, "\nMéthode DWT+DCT:\n")
            self.details_text.insert(tk.END, f"  - Succès: {'Oui' if attack_result['dwt_dct']['success'] else 'Non'}\n")
            
            if "error" in attack_result["dwt_dct"]:
                self.details_text.insert(tk.END, f"  - Erreur: {attack_result['dwt_dct']['error']}\n")
            else:
                self.details_text.insert(tk.END, f"  - Texte extrait: {attack_result['dwt_dct']['extracted_text']}\n")
                
                # Métriques de qualité après attaque (DWT+DCT)
                self.details_text.insert(tk.END, "  - Métriques de qualité après attaque:\n")
                self.details_text.insert(tk.END, f"    - SNR: {attack_result['dwt_dct']['quality_metrics']['snr']:.2f} dB\n")
                self.details_text.insert(tk.END, f"    - PSNR: {attack_result['dwt_dct']['quality_metrics']['psnr']:.2f} dB\n")
                self.details_text.insert(tk.END, f"    - MSE: {attack_result['dwt_dct']['quality_metrics']['mse']:.6f}\n")
                self.details_text.insert(tk.END, f"    - NCC: {attack_result['dwt_dct']['quality_metrics']['ncc']:.4f}\n")
            
            # Comparaison
            dct_success = attack_result["dct"]["success"]
            dwt_dct_success = attack_result["dwt_dct"]["success"]
            
            better_method = "Égal"
            if dct_success and not dwt_dct_success:
                better_method = "DCT"
            elif dwt_dct_success and not dct_success:
                better_method = "DWT+DCT"
            elif dct_success and dwt_dct_success:
                # Si les deux méthodes fonctionnent, vérifier les métriques de qualité
                dct_snr = attack_result["dct"]["quality_metrics"]["snr"]
                dwt_dct_snr = attack_result["dwt_dct"]["quality_metrics"]["snr"]
                better_method = "DWT+DCT" if dwt_dct_snr > dct_snr else "DCT" if dct_snr > dwt_dct_snr else "Égal"
            
            self.details_text.insert(tk.END, f"\nMéthode la plus performante pour cette attaque: {better_method}\n\n")
            self.details_text.insert(tk.END, "-" * 40 + "\n\n")
        
        # Appliquer des tags de mise en forme
        self.details_text.tag_configure("header", font=("Arial", 12, "bold"))
        self.details_text.tag_configure("section", font=("Arial", 11, "bold"))
        self.details_text.tag_configure("subsection", font=("Arial", 10, "bold"))
        
        # Défiler vers le haut
        self.details_text.see("1.0")

    def generate_graph(self):
        """Génère un graphique en fonction des paramètres sélectionnés"""
        if not self.results:
            messagebox.showinfo("Information", "Aucun résultat d'analyse disponible. Veuillez d'abord exécuter une analyse.")
            return
        
        graph_type = self.graph_type_var.get()
        selected_file = self.graph_file_var.get()
        selected_attack = self.graph_attack_var.get()
        
        # Effacer le graphique précédent
        self.figure.clear()
        
        # Si "Tous les fichiers" est sélectionné, utiliser tous les résultats
        if selected_file == "Tous les fichiers":
            file_results = self.results
        else:
            # Sinon, utiliser uniquement le fichier sélectionné
            if selected_file not in self.results:
                messagebox.showerror("Erreur", "Fichier non trouvé dans les résultats.")
                return
            file_results = {selected_file: self.results[selected_file]}
        
        if graph_type == "quality":
            self.generate_quality_graph(file_results)
        elif graph_type == "robustness":
            self.generate_robustness_graph(file_results)
        elif graph_type == "comparison":
            self.generate_comparison_graph(file_results)
        elif graph_type == "detailed_attack":
            if selected_attack == "Toutes les attaques":
                messagebox.showinfo("Information", "Veuillez sélectionner une attaque spécifique pour ce type de graphique.")
                return
            self.generate_detailed_attack_graph(file_results, selected_attack)
        
        self.canvas.draw()

    def generate_quality_graph(self, file_results):
        """Génère un graphique des métriques de qualité"""
        # Préparer les données
        file_names = list(file_results.keys())
        metrics = ["snr", "psnr", "mse", "ncc"]
        metric_labels = ["SNR (dB)", "PSNR (dB)", "MSE", "NCC"]
        
        # Créer un subplot pour chaque métrique
        fig = self.figure
        fig.suptitle("Comparaison des métriques de qualité", fontsize=16)
        
        for i, (metric, label) in enumerate(zip(metrics, metric_labels)):
            ax = fig.add_subplot(2, 2, i+1)
            
            dct_values = []
            dwt_dct_values = []
            
            for file in file_names:
                dct_values.append(file_results[file]["quality_metrics"][metric]["dct"])
                dwt_dct_values.append(file_results[file]["quality_metrics"][metric]["dwt_dct"])
            
            # Pour MSE, une valeur plus basse est meilleure
            if metric == "mse":
                ax.set_title(f"{label} (valeur plus basse = meilleure)", fontsize=10)
            else:
                ax.set_title(f"{label} (valeur plus élevée = meilleure)", fontsize=10)
            
            x = np.arange(len(file_names))
            width = 0.35
            
            ax.bar(x - width/2, dct_values, width, label='DCT', color='blue', alpha=0.7)
            ax.bar(x + width/2, dwt_dct_values, width, label='DWT+DCT', color='green', alpha=0.7)
            
            ax.set_xticks(x)
            if len(file_names) > 5:
                # Si trop de fichiers, afficher uniquement les indices
                ax.set_xticklabels([f"#{i+1}" for i in range(len(file_names))], rotation=45, ha='right', fontsize=8)
            else:
                # Sinon, afficher les noms de fichiers raccourcis
                ax.set_xticklabels([os.path.basename(f) for f in file_names], rotation=45, ha='right', fontsize=8)
            
            ax.legend()
            ax.grid(True, linestyle='--', alpha=0.7)
            
            # Ajouter les valeurs sur les barres
            for j, v in enumerate(dct_values):
                ax.text(j - width/2, v * 1.01, f"{v:.2f}" if metric != "mse" else f"{v:.6f}", 
                       ha='center', va='bottom', fontsize=8, rotation=90)
            
            for j, v in enumerate(dwt_dct_values):
                ax.text(j + width/2, v * 1.01, f"{v:.2f}" if metric != "mse" else f"{v:.6f}", 
                       ha='center', va='bottom', fontsize=8, rotation=90)
        
        fig.tight_layout(rect=[0, 0, 1, 0.95])

    def generate_robustness_graph(self, file_results):
        """Génère un graphique des résultats de robustesse"""
        # Préparer les données
        file_names = list(file_results.keys())
        
        # Déterminer les types d'attaques communs à tous les fichiers
        attack_types = set()
        for file in file_names:
            attack_types.update(file_results[file]["robustness_results"].keys())
        attack_types = sorted(attack_types)
        
        if not attack_types:
            messagebox.showinfo("Information", "Aucun résultat de robustesse disponible.")
            return
        
        # Créer le graphique
        fig = self.figure
        fig.suptitle("Taux de succès des méthodes par type d'attaque", fontsize=16)
        
        ax = fig.add_subplot(111)
        
        # Préparer les données pour le graphique
        dct_success_rates = []
        dwt_dct_success_rates = []
        
        for attack in attack_types:
            dct_success = 0
            dwt_dct_success = 0
            total_files = 0
            
            for file in file_names:
                if attack in file_results[file]["robustness_results"]:
                    total_files += 1
                    if file_results[file]["robustness_results"][attack]["dct"]["success"]:
                        dct_success += 1
                    if file_results[file]["robustness_results"][attack]["dwt_dct"]["success"]:
                        dwt_dct_success += 1
            
            if total_files > 0:
                dct_success_rates.append(dct_success / total_files * 100)
                dwt_dct_success_rates.append(dwt_dct_success / total_files * 100)
            else:
                dct_success_rates.append(0)
                dwt_dct_success_rates.append(0)
        
        # Tracer le graphique
        x = np.arange(len(attack_types))
        width = 0.35
        
        ax.bar(x - width/2, dct_success_rates, width, label='DCT', color='blue', alpha=0.7)
        ax.bar(x + width/2, dwt_dct_success_rates, width, label='DWT+DCT', color='green', alpha=0.7)
        
        ax.set_xlabel('Type d\'attaque')
        ax.set_ylabel('Taux de succès (%)')
        ax.set_title('Taux de succès de l\'extraction du watermark après attaque')
        ax.set_xticks(x)
        ax.set_xticklabels([a.capitalize() for a in attack_types], rotation=45, ha='right')
        ax.legend()
        
        ax.set_ylim(0, 105)  # Limite à 105% pour la lisibilité
        ax.grid(True, linestyle='--', alpha=0.7)
        
        # Ajouter les valeurs sur les barres
        for i, v in enumerate(dct_success_rates):
            ax.text(i - width/2, v + 2, f"{v:.1f}%", ha='center', va='bottom')
        
        for i, v in enumerate(dwt_dct_success_rates):
            ax.text(i + width/2, v + 2, f"{v:.1f}%", ha='center', va='bottom')
        
        fig.tight_layout(rect=[0, 0, 1, 0.95])

    def generate_comparison_graph(self, file_results):
        """Génère un graphique comparatif global des deux méthodes"""
        # Préparer les données
        file_names = list(file_results.keys())
        
        # Calculer les statistiques globales
        overall_stats = {
            "quality": {
                "dct": {"better_count": 0},
                "dwt_dct": {"better_count": 0},
                "total": 0
            },
            "robustness": {
                "dct": {"better_count": 0},
                "dwt_dct": {"better_count": 0},
                "total": 0
            }
        }
        
        metrics = ["snr", "psnr", "mse", "ncc"]
        
        for file in file_names:
            # Qualité
            for metric in metrics:
                overall_stats["quality"]["total"] += 1
                
                dct_value = file_results[file]["quality_metrics"][metric]["dct"]
                dwt_dct_value = file_results[file]["quality_metrics"][metric]["dwt_dct"]
                
                if metric == "mse":
                    # Pour MSE, une valeur plus basse est meilleure
                    if dct_value < dwt_dct_value:
                        overall_stats["quality"]["dct"]["better_count"] += 1
                    elif dwt_dct_value < dct_value:
                        overall_stats["quality"]["dwt_dct"]["better_count"] += 1
                else:
                    # Pour les autres métriques, une valeur plus élevée est meilleure
                    if dct_value > dwt_dct_value:
                        overall_stats["quality"]["dct"]["better_count"] += 1
                    elif dwt_dct_value > dct_value:
                        overall_stats["quality"]["dwt_dct"]["better_count"] += 1
            
            # Robustesse
            for attack_type, attack_result in file_results[file]["robustness_results"].items():
                overall_stats["robustness"]["total"] += 1
                
                dct_success = attack_result["dct"]["success"]
                dwt_dct_success = attack_result["dwt_dct"]["success"]
                
                if dct_success and not dwt_dct_success:
                    overall_stats["robustness"]["dct"]["better_count"] += 1
                elif dwt_dct_success and not dct_success:
                    overall_stats["robustness"]["dwt_dct"]["better_count"] += 1
                elif dct_success and dwt_dct_success:
                    # Si les deux méthodes réussissent, vérifier les métriques de qualité
                    dct_snr = attack_result["dct"]["quality_metrics"]["snr"]
                    dwt_dct_snr = attack_result["dwt_dct"]["quality_metrics"]["snr"]
                    if dct_snr > dwt_dct_snr:
                        overall_stats["robustness"]["dct"]["better_count"] += 1
                    elif dwt_dct_snr > dct_snr:
                        overall_stats["robustness"]["dwt_dct"]["better_count"] += 1
        
        # Créer le graphique
        fig = self.figure
        fig.suptitle("Comparaison globale des méthodes", fontsize=16)
        
        # Créer deux sous-graphiques côte à côte
        ax1 = fig.add_subplot(121)
        ax2 = fig.add_subplot(122)
        
        # Graphique des métriques de qualité
        quality_labels = ['DCT meilleure', 'DWT+DCT meilleure', 'Égales']
        quality_sizes = [
            overall_stats["quality"]["dct"]["better_count"],
            overall_stats["quality"]["dwt_dct"]["better_count"],
            overall_stats["quality"]["total"] - 
            overall_stats["quality"]["dct"]["better_count"] -
            overall_stats["quality"]["dwt_dct"]["better_count"]
        ]
        
        ax1.pie(quality_sizes, labels=quality_labels, autopct='%1.1f%%',
                startangle=90, colors=['blue', 'green', 'gray'])
        ax1.set_title('Métriques de qualité')
        
        # Graphique de robustesse
        robustness_labels = ['DCT meilleure', 'DWT+DCT meilleure', 'Égales']
        robustness_sizes = [
            overall_stats["robustness"]["dct"]["better_count"],
            overall_stats["robustness"]["dwt_dct"]["better_count"],
            overall_stats["robustness"]["total"] - 
            overall_stats["robustness"]["dct"]["better_count"] -
            overall_stats["robustness"]["dwt_dct"]["better_count"]
        ]
        
        ax2.pie(robustness_sizes, labels=robustness_labels, autopct='%1.1f%%',
                startangle=90, colors=['blue', 'green', 'gray'])
        ax2.set_title('Résistance aux attaques')
        
        fig.tight_layout()

    def generate_detailed_attack_graph(self, file_results, attack_type):
        """Génère un graphique détaillé pour un type d'attaque spécifique"""
        # Préparer les données
        file_names = list(file_results.keys())
        
        dct_snr_values = []
        dwt_dct_snr_values = []
        dct_success = []
        dwt_dct_success = []
        
        for file in file_names:
            if attack_type not in file_results[file]["robustness_results"]:
                continue
                
            attack_result = file_results[file]["robustness_results"][attack_type]
            
            if "quality_metrics" in attack_result["dct"]:
                dct_snr_values.append(attack_result["dct"]["quality_metrics"]["snr"])
                dct_success.append(attack_result["dct"]["success"])
            else:
                dct_snr_values.append(0)
                dct_success.append(False)
                
            if "quality_metrics" in attack_result["dwt_dct"]:
                dwt_dct_snr_values.append(attack_result["dwt_dct"]["quality_metrics"]["snr"])
                dwt_dct_success.append(attack_result["dwt_dct"]["success"])
            else:
                dwt_dct_snr_values.append(0)
                dwt_dct_success.append(False)
        
        if not file_names:
            messagebox.showinfo("Information", f"Aucun résultat disponible pour l'attaque {attack_type}.")
            return
        
        # Créer le graphique
        fig = self.figure
        fig.suptitle(f"Analyse détaillée pour l'attaque: {attack_type.capitalize()}", fontsize=16)
        
        # Créer deux sous-graphiques
        ax1 = fig.add_subplot(211)
        ax2 = fig.add_subplot(212)
        
        # Graphique SNR
        x = np.arange(len(file_names))
        width = 0.35
        
        ax1.bar(x - width/2, dct_snr_values, width, label='DCT', color='blue', alpha=0.7)
        ax1.bar(x + width/2, dwt_dct_snr_values, width, label='DWT+DCT', color='green', alpha=0.7)
        
        ax1.set_ylabel('SNR (dB)')
        ax1.set_title('SNR après attaque')
        ax1.set_xticks(x)
        
        if len(file_names) > 5:
            ax1.set_xticklabels([f"#{i+1}" for i in range(len(file_names))], rotation=45, ha='right', fontsize=8)
        else:
            ax1.set_xticklabels([os.path.basename(f) for f in file_names], rotation=45, ha='right', fontsize=8)
        
        ax1.legend()
        ax1.grid(True, linestyle='--', alpha=0.7)
        
        # Graphique de succès
        success_data = {
            'DCT': sum(dct_success),
            'DWT+DCT': sum(dwt_dct_success)
        }
        
        bars = ax2.bar(success_data.keys(), success_data.values(), color=['blue', 'green'], alpha=0.7)
        
        ax2.set_ylabel('Nombre de succès')
        ax2.set_title('Succès de récupération du watermark')
        ax2.set_ylim(0, len(file_names) + 0.5)
        ax2.grid(True, linestyle='--', alpha=0.7)
        
        # Ajouter les valeurs sur les barres
        for bar in bars:
            height = bar.get_height()
            ax2.text(bar.get_x() + bar.get_width()/2., height + 0.1,
                    f"{height} / {len(file_names)} ({height/len(file_names)*100:.1f}%)",
                    ha='center', va='bottom')
        
        fig.tight_layout()

    def generate_full_report(self):
        """Génère un rapport complet de l'analyse comparative"""
        if not self.results:
            messagebox.showinfo("Information", "Aucun résultat d'analyse disponible. Veuillez d'abord exécuter une analyse.")
            return
        
        # Effacer le rapport précédent
        self.report_text.delete(1.0, tk.END)
        
        # En-tête du rapport
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.report_text.insert(tk.END, f"RAPPORT D'ANALYSE COMPARATIVE DES MÉTHODES DE WATERMARKING\n", "header")
        self.report_text.insert(tk.END, f"Date: {timestamp}\n", "date")
        self.report_text.insert(tk.END, "=" * 80 + "\n\n")
        
        # Résumé des paramètres
        self.report_text.insert(tk.END, "1. RÉSUMÉ DES PARAMÈTRES\n", "section")
        self.report_text.insert(tk.END, "-" * 40 + "\n")
        
        # Utiliser les paramètres du premier fichier analysé
        first_file = list(self.results.keys())[0]
        parameters = self.results[first_file]["parameters"]
        
        self.report_text.insert(tk.END, f"Texte du watermark: {parameters['watermark_text']}\n")
        self.report_text.insert(tk.END, f"Longueur de segment: {parameters['segment_length']}\n")
        self.report_text.insert(tk.END, f"Graine aléatoire: {parameters['seed']}\n")
        self.report_text.insert(tk.END, f"Bande de fréquence: {parameters['band_lower_pct']}% - {parameters['band_upper_pct']}%\n")
        self.report_text.insert(tk.END, f"Nombre de coefficients par bit: {parameters['n_coeffs']}\n")
        self.report_text.insert(tk.END, f"Paramètres DWT: Niveau={parameters['dwt_level']}, Ondelette={parameters['dwt_wavelet']}, Coeff={parameters['dwt_coeff_type']}\n\n")
        
        # Résumé des fichiers analysés
        self.report_text.insert(tk.END, "2. FICHIERS ANALYSÉS\n", "section")
        self.report_text.insert(tk.END, "-" * 40 + "\n")
        
        file_table = f"{'#':<3} {'Fichier':<40} {'Format':<6} {'Durée (s)':<12} {'Taille (Ko)':<12}\n"
        file_table += "-" * 80 + "\n"
        
        for i, file in enumerate(self.results.keys()):
            file_info = self.results[file]["file_info"]
            file_table += f"{i+1:<3} {os.path.basename(file):<40} {file_info['format']:<6} {file_info['duration']:<12.2f} {file_info['size']/1024:<12.2f}\n"
        
        self.report_text.insert(tk.END, file_table + "\n")
        
        # Résumé des métriques de qualité
        self.report_text.insert(tk.END, "3. SYNTHÈSE DES MÉTRIQUES DE QUALITÉ\n", "section")
        self.report_text.insert(tk.END, "-" * 40 + "\n")
        
        metrics = ["snr", "psnr", "mse", "ncc"]
        metric_names = {"snr": "SNR (dB)", "psnr": "PSNR (dB)", "mse": "MSE", "ncc": "NCC"}
        
        quality_table = f"{'Métrique':<15} {'DCT (moy.)':<15} {'DWT+DCT (moy.)':<15} {'Différence':<15} {'Meilleure':<10}\n"
        quality_table += "-" * 70 + "\n"
        
        for metric in metrics:
            dct_values = []
            dwt_dct_values = []
            
            for file in self.results:
                dct_values.append(self.results[file]["quality_metrics"][metric]["dct"])
                dwt_dct_values.append(self.results[file]["quality_metrics"][metric]["dwt_dct"])
            
            dct_avg = sum(dct_values) / len(dct_values)
            dwt_dct_avg = sum(dwt_dct_values) / len(dwt_dct_values)
            diff = dwt_dct_avg - dct_avg
            
            if metric == "mse":
                better = "DCT" if dct_avg < dwt_dct_avg else "DWT+DCT" if dwt_dct_avg < dct_avg else "Égal"
                format_str = ".6f"
            else:
                better = "DWT+DCT" if dwt_dct_avg > dct_avg else "DCT" if dct_avg > dwt_dct_avg else "Égal"
                format_str = ".2f"
            dct_formatted = f"{dct_avg:15{format_str}}"
            dwt_dct_formatted = f"{dwt_dct_avg:15{format_str}}"
            diff_formatted = f"{diff:+15{format_str}}"
            quality_table += f"{metric_names[metric]:<15} {dct_formatted} {dwt_dct_formatted} {diff_formatted} {better:<10}\n"
        
        self.report_text.insert(tk.END, quality_table + "\n")
        
        # Résumé des résultats de robustesse
        self.report_text.insert(tk.END, "4. SYNTHÈSE DE LA ROBUSTESSE AUX ATTAQUES\n", "section")
        self.report_text.insert(tk.END, "-" * 40 + "\n")
        
        # Déterminer tous les types d'attaques
        attack_types = set()
        for file in self.results:
            attack_types.update(self.results[file]["robustness_results"].keys())
        attack_types = sorted(attack_types)
        
        robustness_table = f"{'Type d\'attaque':<20} {'DCT (réussite)':<20} {'DWT+DCT (réussite)':<20} {'Meilleure':<10}\n"
        robustness_table += "-" * 75 + "\n"
        
        for attack in attack_types:
            dct_success = 0
            dwt_dct_success = 0
            total_files = 0
            
            for file in self.results:
                if attack in self.results[file]["robustness_results"]:
                    total_files += 1
                    if self.results[file]["robustness_results"][attack]["dct"]["success"]:
                        dct_success += 1
                    if self.results[file]["robustness_results"][attack]["dwt_dct"]["success"]:
                        dwt_dct_success += 1
            
            dct_rate = dct_success / total_files * 100 if total_files > 0 else 0
            dwt_dct_rate = dwt_dct_success / total_files * 100 if total_files > 0 else 0
            
            better = "DCT" if dct_rate > dwt_dct_rate else "DWT+DCT" if dwt_dct_rate > dct_rate else "Égal"
            
            robustness_table += f"{attack.capitalize():<20} {f'{dct_success}/{total_files} ({dct_rate:.1f}%)':<20} {f'{dwt_dct_success}/{total_files} ({dwt_dct_rate:.1f}%)':<20} {better:<10}\n"
        
        self.report_text.insert(tk.END, robustness_table + "\n")
        
        # Conclusion
        self.report_text.insert(tk.END, "5. CONCLUSION\n", "section")
        self.report_text.insert(tk.END, "-" * 40 + "\n")
        
        # Calculer les statistiques globales pour la conclusion
        quality_stats = {"dct": 0, "dwt_dct": 0, "equal": 0}
        
        for file in self.results:
            for metric in metrics:
                dct_value = self.results[file]["quality_metrics"][metric]["dct"]
                dwt_dct_value = self.results[file]["quality_metrics"][metric]["dwt_dct"]
                
                if metric == "mse":
                    # Pour MSE, une valeur plus basse est meilleure
                    if dct_value < dwt_dct_value:
                        quality_stats["dct"] += 1
                    elif dwt_dct_value < dct_value:
                        quality_stats["dwt_dct"] += 1
                    else:
                        quality_stats["equal"] += 1
                else:
                    # Pour les autres métriques, une valeur plus élevée est meilleure
                    if dct_value > dwt_dct_value:
                        quality_stats["dct"] += 1
                    elif dwt_dct_value > dct_value:
                        quality_stats["dwt_dct"] += 1
                    else:
                        quality_stats["equal"] += 1
        
        robustness_stats = {"dct": 0, "dwt_dct": 0, "equal": 0, "total": 0}
        
        for file in self.results:
            for attack in self.results[file]["robustness_results"]:
                robustness_stats["total"] += 1
                dct_success = self.results[file]["robustness_results"][attack]["dct"]["success"]
                dwt_dct_success = self.results[file]["robustness_results"][attack]["dwt_dct"]["success"]
                
                if dct_success and not dwt_dct_success:
                    robustness_stats["dct"] += 1
                elif dwt_dct_success and not dct_success:
                    robustness_stats["dwt_dct"] += 1
                elif dct_success and dwt_dct_success:
                    # Les deux ont réussi, comparer les métriques de qualité
                    try:
                        dct_snr = self.results[file]["robustness_results"][attack]["dct"]["quality_metrics"]["snr"]
                        dwt_dct_snr = self.results[file]["robustness_results"][attack]["dwt_dct"]["quality_metrics"]["snr"]
                        
                        if dct_snr > dwt_dct_snr:
                            robustness_stats["dct"] += 1
                        elif dwt_dct_snr > dct_snr:
                            robustness_stats["dwt_dct"] += 1
                        else:
                            robustness_stats["equal"] += 1
                    except:
                        robustness_stats["equal"] += 1
                else:
                    robustness_stats["equal"] += 1
        
        # Générer la conclusion
        quality_total = quality_stats["dct"] + quality_stats["dwt_dct"] + quality_stats["equal"]
        quality_dct_pct = quality_stats["dct"] / quality_total * 100
        quality_dwt_dct_pct = quality_stats["dwt_dct"] / quality_total * 100
        quality_equal_pct = quality_stats["equal"] / quality_total * 100
        
        robustness_total = robustness_stats["total"]
        robustness_dct_pct = robustness_stats["dct"] / robustness_total * 100
        robustness_dwt_dct_pct = robustness_stats["dwt_dct"] / robustness_total * 100
        robustness_equal_pct = robustness_stats["equal"] / robustness_total * 100
        
        conclusion = "Analyse de la qualité sonore:\n"
        conclusion += f"- La méthode DCT est meilleure dans {quality_dct_pct:.1f}% des cas.\n"
        conclusion += f"- La méthode DWT+DCT est meilleure dans {quality_dwt_dct_pct:.1f}% des cas.\n"
        conclusion += f"- Les méthodes sont équivalentes dans {quality_equal_pct:.1f}% des cas.\n\n"
        
        conclusion += "Analyse de la robustesse aux attaques:\n"
        conclusion += f"- La méthode DCT est plus robuste dans {robustness_dct_pct:.1f}% des cas.\n"
        conclusion += f"- La méthode DWT+DCT est plus robuste dans {robustness_dwt_dct_pct:.1f}% des cas.\n"
        conclusion += f"- Les méthodes sont équivalentes dans {robustness_equal_pct:.1f}% des cas.\n\n"
        
        best_quality = "DCT" if quality_dct_pct > quality_dwt_dct_pct else "DWT+DCT" if quality_dwt_dct_pct > quality_dct_pct else "Les deux méthodes sont équivalentes"
        best_robustness = "DCT" if robustness_dct_pct > robustness_dwt_dct_pct else "DWT+DCT" if robustness_dwt_dct_pct > robustness_dct_pct else "Les deux méthodes sont équivalentes"
        
        conclusion += f"En résumé, {best_quality} offre une meilleure qualité sonore, et {best_robustness} offre une meilleure robustesse aux attaques.\n\n"
        
        if best_quality == best_robustness and best_quality != "Les deux méthodes sont équivalentes":
            conclusion += f"La méthode {best_quality} est globalement supérieure pour ce corpus de test."
        else:
            conclusion += "Le choix entre les deux méthodes dépendra donc des priorités spécifiques de l'application :\n"
            conclusion += "- Privilégier la qualité sonore : choisir la méthode " + best_quality + "\n"
            conclusion += "- Privilégier la robustesse : choisir la méthode " + best_robustness
        
        self.report_text.insert(tk.END, conclusion)
        
        # Appliquer des tags de mise en forme
        self.report_text.tag_configure("header", font=("Arial", 14, "bold"))
        self.report_text.tag_configure("date", font=("Arial", 10, "italic"))
        self.report_text.tag_configure("section", font=("Arial", 12, "bold"))
        
        # Défiler vers le haut
        self.report_text.see("1.0")
        
        # Option pour sauvegarder le rapport
        response = messagebox.askyesno(
            "Rapport généré",
            "Le rapport a été généré avec succès. Voulez-vous l'enregistrer dans un fichier texte?"
        )
        
        if response:
            file_path = filedialog.asksaveasfilename(
                defaultextension=".txt",
                filetypes=[("Fichiers texte", "*.txt"), ("Tous les fichiers", "*.*")],
                title="Enregistrer le rapport"
            )
            
            if file_path:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(self.report_text.get(1.0, tk.END))
                messagebox.showinfo("Succès", f"Rapport enregistré dans {file_path}")


if __name__ == "__main__":
    root = tk.Tk()
    app = WatermarkComparisonApp(root)
    root.mainloop()
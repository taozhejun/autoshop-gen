"""AutoShop 系统参数 (Config.sdt) 与 CAN 端口配置 (PortConfig.cfg) 读写器。

二进制格式经 global.dll (CSysBlockData_HC::Serialize, 0x10054bf0 / 0x100540b0 / 0x10054960)
与 ElementEntity.dll (CPortConfigData_HC) 逆向核实，并在空模板与参考工程上逐字节无损往返验证。

Config.sdt (ver=5.1, fsv=2.4):
  - 0x0000..0x00d8 (217B): CBaseData 头 (含 4 个 CLVTItem)
  - 0x00d9..0x013c (100B): 50 个基础系统字 (uint16 BE)
  - 0x013d..0x014e (18B):  H530/H5U/H6U 系统参数 (9 个 uint16 BE):
      0x013d: scan_timeout_ms (默认 1000)
      0x013f: watchdog_ms     (默认 200)
      0x0141: x_filter_ms     (默认 10)
      0x0143: reserved0       (默认 0)
      0x0145: reserved1_hi    (默认 0xffff)
      0x0147: reserved1_lo    (默认 0xffff)
      0x0149: x_filter_g1_ms  (默认 10)
      0x014b: x_filter_g2_ms  (默认 5)
      0x014d: x_filter_g3_ms  (默认 10)
  - 0x014f (4B, uint32 LE): 串口数量 N
  - 0x0153.. (N * 32B): 每个 _H530_COM_CFG 占 32 字节:
      +0x00 (1B): protocol    (0=自由协议, 1=Modbus RTU, 2=Modbus ASCII)
      +0x01 (4B, <I): baudrate (默认 9600)
      +0x05 (1B): data_bits   (7 或 8, 默认 8)
      +0x06 (1B): parity      (0=无校验, 1=奇校验, 2=偶校验)
      +0x07 (1B): stop_bits   (1 或 2, 默认 2)
      +0x08 (1B): mode        (0=从站, 1=主站)
      +0x09 (1B): station_id  (1..247, 默认 1)
      +0x0a (2B, <H): frame_param (默认 2)
      +0x0c (16B): reserved   (全 0)
      +0x1c (4B, <I): port_id (0=COM0, 1=COM1, ...)

PortConfig.cfg (ver=2.0, fsv=2.4):
  - 0x0000..0x00cf (208B): CBaseData 头
  - 0x00d0 (1B): protocol     (0=CANlink/未启用, 1=CANopen)
  - 0x00d1 (2B, <H): station_id    (默认 1)
  - 0x00d3 (2B, <H): mode          (默认 1)
  - 0x00d5 (2B, <H): max_node      (默认 63)
  - 0x00d7 (2B, <H): baudrate_kbps (默认 500)
"""
import struct

VALID_BAUDRATES = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)
VALID_CAN_BAUDRATES = (10, 20, 50, 100, 125, 250, 500, 800, 1000)

PARITY_MAP = {'NONE': 0, 'N': 0, 'ODD': 1, 'O': 1, 'EVEN': 2, 'E': 2}
PROTOCOL_MAP = {'FREE': 0, 'MODBUS_RTU': 1, 'RTU': 1, 'MODBUS_ASCII': 2, 'ASCII': 2}
MODE_MAP = {'SLAVE': 0, 'MASTER': 1}
CAN_PROTOCOL_MAP = {'CANLINK': 0, 'NONE': 0, 'CANOPEN': 1}

SDT_SYS_OFFS = {
    'scan_timeout_ms': 0x013d,
    'watchdog_ms':     0x013f,
    'x_filter_ms':     0x0141,
    'x_filter_g1_ms':  0x0149,
    'x_filter_g2_ms':  0x014b,
    'x_filter_g3_ms':  0x014d,
}
SDT_COM_COUNT_OFF = 0x014f
SDT_COM_REC_SIZE = 32

PORT_BODY_OFF = 0x00d0
PORT_BODY_SIZE = 9


def _norm_enum(val, mapping, name):
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        u = val.strip().upper()
        if u in mapping:
            return mapping[u]
    raise ValueError(f'{name} 无效取值: {val!r} (支持 {sorted(mapping)} 或对应整数)')


class ComPort:
    def __init__(self, port_id=0, protocol=1, baudrate=9600, data_bits=8,
                 parity=0, stop_bits=2, mode=0, station_id=1, frame_param=2,
                 reserved=b'\x00' * 16):
        self.port_id = int(port_id)
        self.protocol = _norm_enum(protocol, PROTOCOL_MAP, 'protocol')
        self.baudrate = int(baudrate)
        self.data_bits = int(data_bits)
        self.parity = _norm_enum(parity, PARITY_MAP, 'parity')
        self.stop_bits = int(stop_bits)
        self.mode = _norm_enum(mode, MODE_MAP, 'mode')
        self.station_id = int(station_id)
        self.frame_param = int(frame_param)
        self.reserved = bytes(reserved)
        self.validate()

    def validate(self):
        if self.baudrate not in VALID_BAUDRATES:
            raise ValueError(f'串口波特率不支持: {self.baudrate} (支持 {VALID_BAUDRATES})')
        if self.data_bits not in (7, 8):
            raise ValueError(f'串口数据位只能是 7 或 8: {self.data_bits}')
        if self.parity not in (0, 1, 2):
            raise ValueError(f'串口校验位只能是 0/1/2: {self.parity}')
        if self.stop_bits not in (1, 2):
            raise ValueError(f'串口停止位只能是 1 或 2: {self.stop_bits}')
        if not (0 <= self.station_id <= 247):
            raise ValueError(f'串口站号超出范围(0..247): {self.station_id}')
        if len(self.reserved) != 16:
            raise ValueError(f'reserved 必须 16 字节: {len(self.reserved)}')

    @classmethod
    def parse(cls, data, off=0):
        proto, baud, dbits, par, sbits, mode, sid, fparam = struct.unpack_from('<BIBBBBBH', data, off)
        res = data[off + 12:off + 28]
        (pid,) = struct.unpack_from('<I', data, off + 28)
        return cls(
            port_id=pid, protocol=proto, baudrate=baud, data_bits=dbits,
            parity=par, stop_bits=sbits, mode=mode, station_id=sid,
            frame_param=fparam, reserved=res,
        )

    def dump(self):
        self.validate()
        return (
            struct.pack('<BIBBBBBH',
                        self.protocol, self.baudrate, self.data_bits,
                        self.parity, self.stop_bits, self.mode,
                        self.station_id, self.frame_param)
            + self.reserved
            + struct.pack('<I', self.port_id)
        )

    def to_dict(self):
        return {
            'port_id': self.port_id,
            'protocol': self.protocol,
            'baudrate': self.baudrate,
            'data_bits': self.data_bits,
            'parity': self.parity,
            'stop_bits': self.stop_bits,
            'mode': self.mode,
            'station_id': self.station_id,
            'frame_param': self.frame_param,
        }


class SysConfig:
    """Config.sdt 读写器 (保留前缀与未改动字节，支持逐字节无损往返)。"""

    def __init__(self, prefix, com_ports):
        self.prefix = bytearray(prefix)
        self.com_ports = list(com_ports)

    @classmethod
    def parse(cls, data):
        if len(data) < SDT_COM_COUNT_OFF + 4 or not data.startswith(b'AutoShop'):
            raise ValueError(f'不是有效的 Config.sdt (len={len(data)})')
        (cnt,) = struct.unpack_from('<I', data, SDT_COM_COUNT_OFF)
        expected = SDT_COM_COUNT_OFF + 4 + cnt * SDT_COM_REC_SIZE
        if len(data) != expected:
            raise ValueError(f'Config.sdt 长度不匹配: 实际 {len(data)}, 期望 {expected} (com_count={cnt})')
        ports = [ComPort.parse(data, SDT_COM_COUNT_OFF + 4 + i * SDT_COM_REC_SIZE) for i in range(cnt)]
        return cls(data[:SDT_COM_COUNT_OFF], ports)

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            return cls.parse(f.read())

    def get_param(self, key):
        if key not in SDT_SYS_OFFS:
            raise KeyError(f'未知系统参数: {key} (支持 {sorted(SDT_SYS_OFFS)})')
        return struct.unpack_from('>H', self.prefix, SDT_SYS_OFFS[key])[0]

    def set_param(self, key, val):
        if key not in SDT_SYS_OFFS:
            raise KeyError(f'未知系统参数: {key} (支持 {sorted(SDT_SYS_OFFS)})')
        val = int(val)
        if not (0 <= val <= 65535):
            raise ValueError(f'系统参数 {key} 超出 uint16 范围: {val}')
        struct.pack_into('>H', self.prefix, SDT_SYS_OFFS[key], val)

    def set_com_port(self, port_id=0, **kwargs):
        port_id = int(port_id)
        for cp in self.com_ports:
            if cp.port_id == port_id:
                for k, v in kwargs.items():
                    if k == 'parity':
                        v = _norm_enum(v, PARITY_MAP, 'parity')
                    elif k == 'protocol':
                        v = _norm_enum(v, PROTOCOL_MAP, 'protocol')
                    elif k == 'mode':
                        v = _norm_enum(v, MODE_MAP, 'mode')
                    if not hasattr(cp, k):
                        raise KeyError(f'未知串口参数: {k}')
                    setattr(cp, k, int(v) if k != 'reserved' else bytes(v))
                cp.validate()
                return cp
        cp = ComPort(port_id=port_id, **kwargs)
        self.com_ports.append(cp)
        return cp

    def dump(self):
        out = bytearray(self.prefix)
        out += struct.pack('<I', len(self.com_ports))
        for cp in self.com_ports:
            out += cp.dump()
        return bytes(out)

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self.dump())

    def summary(self):
        return {
            'params': {k: self.get_param(k) for k in SDT_SYS_OFFS},
            'com_ports': [cp.to_dict() for cp in self.com_ports],
        }


class PortConfig:
    """PortConfig.cfg 读写器 (CAN 端口配置，支持逐字节无损往返)。"""

    def __init__(self, header, protocol=0, station_id=1, mode=1, max_node=63, baudrate_kbps=500):
        self.header = bytes(header)
        self.protocol = _norm_enum(protocol, CAN_PROTOCOL_MAP, 'protocol')
        self.station_id = int(station_id)
        self.mode = int(mode)
        self.max_node = int(max_node)
        self.baudrate_kbps = int(baudrate_kbps)
        self.validate()

    def validate(self):
        if self.baudrate_kbps not in VALID_CAN_BAUDRATES:
            raise ValueError(f'CAN 波特率(kbps)不支持: {self.baudrate_kbps} (支持 {VALID_CAN_BAUDRATES})')
        if not (0 <= self.station_id <= 127):
            raise ValueError(f'CAN 站号超出范围(0..127): {self.station_id}')
        if not (1 <= self.max_node <= 127):
            raise ValueError(f'CAN 最大节点数超出范围(1..127): {self.max_node}')

    @classmethod
    def parse(cls, data):
        if len(data) != PORT_BODY_OFF + PORT_BODY_SIZE or not data.startswith(b'AutoShop'):
            raise ValueError(f'不是有效的 PortConfig.cfg (len={len(data)})')
        proto, sid, mode, max_node, baud = struct.unpack_from('<BHHHH', data, PORT_BODY_OFF)
        return cls(data[:PORT_BODY_OFF], protocol=proto, station_id=sid,
                   mode=mode, max_node=max_node, baudrate_kbps=baud)

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            return cls.parse(f.read())

    def update(self, **kwargs):
        for k, v in kwargs.items():
            if k == 'protocol':
                v = _norm_enum(v, CAN_PROTOCOL_MAP, 'protocol')
            elif k == 'baudrate':
                k = 'baudrate_kbps'
            if not hasattr(self, k):
                raise KeyError(f'未知 CAN 端口参数: {k}')
            setattr(self, k, int(v))
        self.validate()

    def dump(self):
        self.validate()
        return self.header + struct.pack(
            '<BHHHH', self.protocol, self.station_id, self.mode, self.max_node, self.baudrate_kbps
        )

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self.dump())

    def summary(self):
        return {
            'protocol': self.protocol,
            'station_id': self.station_id,
            'mode': self.mode,
            'max_node': self.max_node,
            'baudrate_kbps': self.baudrate_kbps,
        }

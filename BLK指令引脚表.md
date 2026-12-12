# 梯形图功能块(BLK)指令引脚表

共收录 **141** 条 H5U / Easy 系列官方 BLK 功能块指令（含 127 条 H5U+Easy 通用指令、14 条 Easy 专属指令）。

来源：首批 30 条来自真实 AutoShop 工程文件扫描，其余 111 条提取自 AutoShop 官方设备描述库 `H5U.dll` / `E511-40.dll` 内嵌 `<INSTRUCTION_DESC>` XML，并与《H5U&Easy 系列可编程逻辑控制器指令手册》核对一致。

## 写法

```
"条件 => 指令(引脚名=变量或常数, ...)"
"EN_AX => MC_Power(Axis=K1, Status=AX_ST, Busy=AX_BUSY, Error=AX_ERR, ErrorID=AX_ERRID)"
```

- 使能引脚由梯级条件接入，不用写；没写的引脚留空(`-`)。
- 也可按顺序写：`MC_Power(K1 | M1, -, M2, D9)`，`|` 左输入右输出。
- 写错引脚名会报错并列出可用引脚。
- 轴指令需要工程里有 ECAT 轴配置，否则 AutoShop 报"轴不存在"。
- 标注 `(IN_OUT)` 的引脚在梯形图块中位于左侧输入列，但运行时可被指令读写。

## 目录

- 定时器（4 条）
- 轴控 MC_* (EtherCAT / 脉冲)（52 条）
- 轴控 MC_*_CO (CANopen)（13 条）
- 高速计数 HC_*（6 条）
- 编码器轴 ENC_*（14 条）
- EtherCAT 主站 ETC_*（3 条）
- TCP / UDP 套接字通讯（10 条）
- Modbus / 串口自由协议通讯（5 条）
- EtherNet/IP (CIP) 通讯 EIP_*（14 条）
- CAN 自由协议通讯（2 条）
- SFTP / OPCUA 网络通讯 (Easy)（8 条）
- PID 过程控制（3 条）
- 系统 / 时区 / 授权 / 本地模块（7 条）

## 定时器

### TACR — 时间累加定时器

- 使能引脚: `IN`
- 输入: `PT`, `R`
- 输出: `Q`, `ET`

### TOFR — 关断延时定时器

- 使能引脚: `IN`
- 输入: `PT`, `R`
- 输出: `Q`, `ET`

### TONR — 接通延时定时器

- 使能引脚: `IN`
- 输入: `PT`, `R`
- 输出: `Q`, `ET`

### TPR — 脉冲定时器

- 使能引脚: `IN`
- 输入: `PT`, `R`
- 输出: `Q`, `ET`

## 轴控 MC_* (EtherCAT / 脉冲)

### MC_BacklashCompensate — 反向间隙补偿指令

- 使能引脚: `Enable`
- 输入: `Axis`, `Backlash`, `BacklashVelocity`, `HomeDirection`, `Mode`
- 输出: `CompensateState`, `CurrentBacklash`, `Busy`, `Error`, `ErrorID`

### MC_CamIn — 凸轮开始动作

- 使能引脚: `Execute`
- 输入: `Master`, `Slave`, `CamTable`, `Periodic`, `StartMode`, `StartPosition`, `MasterStartDistance`, `MasterScaling`, `SlaveScaling`, `MasterOffset`, `SlaveOffset`, `ReferenceType`, `Direction`, `BufferMode`
- 输出: `CamInNode`, `InCam`, `InSync`, `EndOfProfile`, `Index`, `Busy`, `Active`, `CommandAborted`, `Error`, `ErrorID`

### MC_CamOut — 解除凸轮动作

- 使能引脚: `Execute`
- 输入: `Slave`, `Deceleration`, `CurveType`, `OutMode`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_DigitalCamSwitch — 电子凸轮挺杆控制

- 使能引脚: `Enable`
- 输入: `Axis`, `ReferenceType`, `Switches`, `Number`, `Channel`
- 输出: `InOperation`, `Busy`, `OutStatus`, `Index`, `CommandAborted`, `Error`, `ErrorID`

### MC_FollowPosition — 基于CSP模式的同步位置指令

- 使能引脚: `Enable`
- 输入: `Axis`, `Position`
- 输出: `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_FollowVelocity — 基于CSP模式的同步速度指令

- 使能引脚: `Enable`
- 输入: `Axis`, `Velocity`
- 输出: `InVelocity`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_GearIn — 齿轮动作开始

- 使能引脚: `Execute`
- 输入: `Master`, `Slave`, `RatioNumerator`, `RatioDenominator`, `ReferenceType`, `Acceleration`, `Deceleration`, `CurveType`
- 输出: `InGear`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_GearInPos — 齿轮指定位置动作开始

- 使能引脚: `Execute`
- 输入: `Master`, `Slave`, `RatioNumerator`, `RatioDenominator`, `ReferenceType`, `MasterSyncPosition`, `SlaveSyncPosition`, `MasterStarDistance`, `Velocity`, `Acceleration`, `Deceleration`, `AvoidReversal`
- 输出: `StartSync`, `InSync`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_GearOut — 解除齿轮动作

- 使能引脚: `Execute`
- 输入: `Slave`, `Deceleration`, `CurveType`, `OutMode`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_GenerateCamTable — 更新凸轮表

- 使能引脚: `Execute`
- 输入: `CamTable`, `CamNode`, `NodeNum`, `Mode`
- 输出: `Done`, `EndPointIndex`, `ErrorNodePointIndex`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_GetCamTableDistance — 获取凸轮表位移

- 使能引脚: `Execute`
- 输入: `CamTable`, `StartPoint`, `EndPoint`, `Phase`
- 输出: `Done`, `Distance`, `Error`, `ErrorID`

### MC_GetCamTablePhase — 获取凸轮表相位

- 使能引脚: `Execute`
- 输入: `CamTable`, `StartPoint`, `EndPoint`, `Distance`
- 输出: `Done`, `Number`, `Phase`, `Error`, `ErrorID`

### MC_GroupPause — 暂停轴组运行

- 使能引脚: `Enable`
- 输入: `Group`, `Deceleration`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_GroupStop — 停止轴组运行

- 使能引脚: `Execute`
- 输入: `Group`, `StopMode`, `Deceleration`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`

### MC_Halt — 暂停-不可恢复

- 使能引脚: `Execute`
- 输入: `Axis`, `Deceleration`, `CurveType`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_Home — 原点回归指令

- 使能引脚: `Execute`
- 输入: `Axis`, `Position`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_ImmediateStop — 急停

- 使能引脚: `Execute`
- 输入: `Axis`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_Jog — 点动

- 使能引脚: `Enable`
- 输入: `Axis`, `JogForward`, `JogBackward`, `Velocity`, `Acceleration`, `Deceleration`, `CurveType`
- 输出: `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_JogP — 基于轮廓模式的点动指令 `[Easy]`

- 使能引脚: `Enable`
- 输入: `Axis`, `JogForward`, `JogBackward`, `Mode`, `Distance`, `Velocity`, `Acceleration`, `Deceleration`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveAbsRelPP — 基于轮廓位置模式的定位指令 `[Easy]`

- 使能引脚: `Execute`
- 输入: `Axis`, `Position`, `Velocity`, `Acceleration`, `Deceleration`, `Mode`, `BufferMode`
- 输出: `Done`, `Busy`, `Active`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveAbsolute — 绝对定位

- 使能引脚: `Execute`
- 输入: `Axis`, `Position`, `Velocity`, `Acceleration`, `Deceleration`, `CurveType`, `Direction`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveBuffer — 多段位置

- 使能引脚: `Execute`
- 输入: `Axis`, `Position`, `Velocity`, `Direction`, `Number`, `Acceleration`, `Deceleration`, `CurveType`, `VelocityMode`, `AbsRelMode`
- 输出: `Done`, `Busy`, `CommandAborted`, `Index`, `Error`, `ErrorID`

### MC_MoveBufferPP — 基于轮廓位置模式的多段定位指令 `[Easy]`

- 使能引脚: `Execute`
- 输入: `Axis`, `Position`, `Velocity`, `Number`, `Acceleration`, `Deceleration`, `AbsRelMode`
- 输出: `Done`, `Busy`, `CommandAborted`, `Index`, `Error`, `ErrorID`

### MC_MoveCircular — 圆弧插补

- 使能引脚: `Execute`
- 输入: `Group`, `CircAxes`, `CircMode`, `AuxPoint`, `EndPoint`, `Velocity`, `Acceleration`, `Deceleration`, `PathChoice`, `CurveType`, `AbsRelMode`, `BufferMode`
- 输出: `Done`, `Busy`, `Active`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveEllipse — 椭圆插补

- 使能引脚: `Execute`
- 输入: `Group`, `CircAxes`, `CircMode`, `NumOfTurns`, `AuxPoint`, `EndPoint`, `AddLength`, `Velocity`, `Acceleration`, `Deceleration`, `PathChoice`, `CurveType`, `BufferMode`
- 输出: `Done`, `Busy`, `Active`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveFeed — 中断定长

- 使能引脚: `Execute`
- 输入: `Axis`, `Position`, `Velocity`, `Acceleration`, `Deceleration`, `CurveType`, `Direction`, `Mode`, `Interrupt`, `FeedDistance`, `FeedVelocity`, `WindowOnly`, `FirstPosition`, `LastPosition`, `ErrorMode`
- 输出: `Done`, `InFeed`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveLinear — 直线插补

- 使能引脚: `Execute`
- 输入: `Group`, `Position`, `Velocity`, `Acceleration`, `Deceleration`, `CurveType`, `AbsRelMode`, `BufferMode`
- 输出: `Done`, `Busy`, `Active`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveRelative — 相对定位

- 使能引脚: `Execute`
- 输入: `Axis`, `Distance`, `Velocity`, `Acceleration`, `Deceleration`, `CurveType`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveSuperImposed — 运动叠加

- 使能引脚: `Execute`
- 输入: `Axis`, `Distance`, `Velocity`, `Acceleration`, `Deceleration`, `CurveType`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveVelocity — 速度指令

- 使能引脚: `Execute`
- 输入: `Axis`, `Velocity`, `Acceleration`, `Deceleration`, `CurveType`
- 输出: `InVelocity`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveVelocityCSV — 基于CSV，脉冲宽度可调的速度指令

- 使能引脚: `Execute`
- 输入: `Axis`, `Velocity`, `Acceleration`, `Deceleration`, `PulseWidth`, `CurveType`
- 输出: `InVelocity`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_MoveVelocityPV — 基于轮廓速度模式的速度指令 `[Easy]`

- 使能引脚: `Execute`
- 输入: `Axis`, `Velocity`, `Acceleration`, `Deceleration`
- 输出: `InVelocity`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_Phasing — 主轴相位偏移

- 使能引脚: `Execute`
- 输入: `Slave`, `PhaseShift`, `Velocity`, `Acceleration`, `Deceleration`, `Mode`
- 输出: `Done`, `Busy`, `Active`, `CommandAborted`, `Error`, `ErrorID`

### MC_Power — 使能

- 使能引脚: `Enable`
- 输入: `Axis`
- 输出: `Status`, `Busy`, `Error`, `ErrorID`

### MC_ReadActualPosition — 读当前位置

- 使能引脚: `Enable`
- 输入: `Axis`
- 输出: `Valid`, `Busy`, `Position`, `Error`, `ErrorID`

### MC_ReadActualTorque — 读当前力矩

- 使能引脚: `Enable`
- 输入: `Axis`
- 输出: `Valid`, `Busy`, `Torque`, `Error`, `ErrorID`

### MC_ReadActualVelocity — 读当前速度

- 使能引脚: `Enable`
- 输入: `Axis`
- 输出: `Valid`, `Busy`, `Velocity`, `Error`, `ErrorID`

### MC_ReadAxisError — 读轴故障

- 使能引脚: `Enable`
- 输入: `Axis`
- 输出: `Valid`, `Busy`, `ServoErrorID`, `AxisErrorID`, `Error`, `ErrorID`

### MC_ReadDigitalInput — 读DI状态

- 使能引脚: `Enable`
- 输入: `Axis`
- 输出: `Valid`, `Busy`, `DIStatus`, `Error`, `ErrorID`

### MC_ReadStatus — 读轴状态

- 使能引脚: `Enable`
- 输入: `Axis`
- 输出: `Valid`, `Busy`, `Disabled`, `ErrorStop`, `Stopping`, `Standstill`, `DiscreteMotion`, `ContinuousMotion`, `SynchronizedMotion`, `Homing`, `ConstantVelocity`, `Accelerating`, `Decelerating`, `Error`, `ErrorID`

### MC_Reset — 复位

- 使能引脚: `Execute`
- 输入: `Axis`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`

### MC_ResetFollowingError — 重置跟随误差指令

- 使能引脚: `Execute`
- 输入: `Axis`, `BufferMode`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_SaveCamTable — 保存凸轮表

- 使能引脚: `Execute`
- 输入: `CamTable`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_SetAxisConfigPara — 设置轴参数

- 使能引脚: `Execute`
- 输入: `Axis`, `ParameterIndex`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_SetOverRide — 超调值设定

- 使能引脚: `Enable`
- 输入: `Axis`, `VelFacter`, `AccFacter`
- 输出: `Enabled`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_SetPosition — 设置当前位置

- 使能引脚: `Execute`
- 输入: `Axis`, `Position`, `Mode`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`

### MC_Stop — 停止指令

- 使能引脚: `Execute`
- 输入: `Axis`, `Deceleration`, `CurveType`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`

### MC_SyncMoveVelocity — 基于CSV，支持PWM波形的同步速度指令

- 使能引脚: `Enable`
- 输入: `Axis`, `Velocity`, `PulseWidth`
- 输出: `InVelocity`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_SyncTorqueControl — 同步力矩控制指令

- 使能引脚: `Enable`
- 输入: `Axis`, `TarTorque`, `Velocity`
- 输出: `InTorque`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_TorqueControl — 力矩控制指令

- 使能引脚: `Execute`
- 输入: `Axis`, `TarTorque`, `TorqueSlope`, `Velocity`
- 输出: `InTorque`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_TorqueControlPT — 基于轮廓转矩模式的转矩控制指令 `[Easy]`

- 使能引脚: `Execute`
- 输入: `Axis`, `TarTorque`, `TorqueSlope`, `Velocity`
- 输出: `InTorque`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### MC_TouchProbe — 探针

- 使能引脚: `Enable`
- 输入: `Axis`, `ProbeID`, `TriggerEdge`, `TerminalSource`, `TriggerMode`, `WindowOnly`, `FirstPosition`, `LastPosition`
- 输出: `Done`, `Busy`, `CommandAborted`, `PosPosition`, `NegPosition`, `Error`, `ErrorID`

## 轴控 MC_*_CO (CANopen)

### MC_Halt_CO — 暂停

- 使能引脚: `Execute`
- 输入: `AxisID`
- 输出: `Done`, `Busy`, `ErrorID`

### MC_Home_CO — 原点回归

- 使能引脚: `Execute`
- 输入: `AxisID`, `Position`
- 输出: `Done`, `Busy`, `ErrorID`

### MC_Jog_CO — 点动

- 使能引脚: `Enable`
- 输入: `AxisID`, `JogForward`, `JogBackward`, `Velocity`, `AccDec`
- 输出: `Busy`, `ErrorID`

### MC_MoveAbsolute_CO — 绝对定位

- 使能引脚: `Execute`
- 输入: `AxisID`, `Position`, `Velocity`, `Acceleration`, `Deceleration`
- 输出: `Done`, `Busy`, `ErrorID`

### MC_MoveRelative_CO — 相对定位

- 使能引脚: `Execute`
- 输入: `AxisID`, `Distance`, `Velocity`, `Acceleration`, `Deceleration`
- 输出: `Done`, `Busy`, `ErrorID`

### MC_MoveVelocity_CO — 速度指令

- 使能引脚: `Enable`
- 输入: `AxisID`, `Velocity`, `Acceleration`, `Deceleration`
- 输出: `InVelocity`, `Busy`, `ErrorID`

### MC_Power_CO — 使能

- 使能引脚: `Enable`
- 输入: `AxisID`
- 输出: `Status`, `ErrorID`

### MC_ReadActualPosition_CO — 读取当前实际位置

- 使能引脚: `Enable`
- 输入: `AxisID`
- 输出: `Position`

### MC_ReadActualVelocity_CO — 读取当前实际速度

- 使能引脚: `Enable`
- 输入: `AxisID`
- 输出: `Velocity`

### MC_ReadParameter_CO — 读参数

- 使能引脚: `Enable`
- 输入: `AxisID`, `ParamIndex`
- 输出: `Value`

### MC_Reset_CO — 复位

- 使能引脚: `Enable`
- 输入: `AxisID`
- 输出: `Done`, `ErrorID`

### MC_Stop_CO — 停止

- 使能引脚: `Execute`
- 输入: `AxisID`
- 输出: `Done`, `Busy`, `ErrorID`

### MC_WriteParameter_CO — 写参数

- 使能引脚: `Enable`
- 输入: `AxisID`, `ParamIndex`, `Value`
- 输出: 无

## 高速计数 HC_*

### HC_ArrayCompare — 高速计数器数组比较

- 使能引脚: `Enable`
- 输入: `Axis`, `Array`, `ArrayLength`, `OutputEnable`, `InterruptMap`
- 输出: `Done`, `Busy`, `NextIndex`, `CommandAborted`, `Error`, `ErrorID`

### HC_Compare — 高速计数器比较

- 使能引脚: `Enable`
- 输入: `Axis`, `Position`, `OutputEnable`, `InterruptMap`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### HC_Counter — 高速计数器使能

- 使能引脚: `Enable`
- 输入: `Axis`, `Invert`
- 输出: `Valid`, `Position`, `Velocity`, `Direction`, `CommandAborted`, `Error`, `ErrorID`

### HC_Preset — 高速计数器预置值

- 使能引脚: `Enable`
- 输入: `Axis`, `TriggerEdge`, `Position`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### HC_StepCompare — 高速计数器等间距离比较

- 使能引脚: `Enable`
- 输入: `Axis`, `StartPosition`, `EndPosition`, `Step`, `OutputEnable`, `InterruptMap`
- 输出: `Done`, `Busy`, `NextIndex`, `CommandAborted`, `Error`, `ErrorID`

### HC_TouchProbe — 高速计数器探针

- 使能引脚: `Enable`
- 输入: `Axis`, `ProbeID`, `TriggerEdge`, `TriggerMode`
- 输出: `Done`, `Busy`, `PosPosition`, `NegPosition`, `CommandAborted`, `Error`, `ErrorID`

## 编码器轴 ENC_*

### ENC_ArrayCompare — 编码器轴数组比较

- 使能引脚: `Enable`
- 输入: `Axis`, `Array`, `Size`, `Mode`, `Parameter`, `OutputEnable`, `InterruptMap`
- 输出: `Done`, `Busy`, `OutStatus`, `Index`, `CommandAborted`, `Error`, `ErrorID`

### ENC_Compare — 编码器轴比较输出（仅本地编码器轴）

- 使能引脚: `Enable`
- 输入: `Axis`, `Position`, `OutputEnable`, `InterruptMap`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### ENC_Counter — 编码器轴使能

- 使能引脚: `Enable`
- 输入: `Axis`, `Invert`
- 输出: `Valid`, `Busy`, `Position`, `Velocity`, `ActDirection`, `PositiveLimit`, `NegativeLimit`, `CommandAborted`, `Error`, `ErrorID`

### ENC_DigitalOutput — 编码器轴数字量输出控制（仅总线编码器轴）

- 使能引脚: `Enable`
- 输入: `Axis`, `Value`
- 输出: `Valid`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### ENC_GroupArrayCompare — 编码器轴组数组比较（仅总线编码器轴）

- 使能引脚: `Enable`
- 输入: `AxisX`, `AxisY`, `Array`, `Size`, `Mode`, `Parameter`, `OutputEnable`, `InterruptMap`
- 输出: `Done`, `Busy`, `OutStatus`, `WarningX`, `WarningY`, `Index`, `CommandAborted`, `Error`, `ErrorID`

### ENC_Preset — 编码器轴预置值

- 使能引脚: `Enable`
- 输入: `Axis`, `TrigerMode`, `Position`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### ENC_ReadStatus — 编码器轴读状态（仅总线编码器轴）

- 使能引脚: `Enable`
- 输入: `Axis`
- 输出: `Valid`, `Busy`, `AxisErrorCode`, `SlaveErrorCode`, `DigitalInput`, `Error`, `ErrorID`

### ENC_Reset — 编码器轴故障复位（仅总线编码器轴）

- 使能引脚: `Execute`
- 输入: `Axis`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### ENC_ResetCompare — 编码器轴复位比较输出（仅总线编码器轴）

- 使能引脚: `Execute`
- 输入: `Axis`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### ENC_SetCompareOutputPara — 设置比较输出配置参数（仅本地编码器轴有效）

- 使能引脚: `Execute`
- 输入: `Axis`, `OutputMode`, `OutputParameter`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### ENC_SetLineRotationMode — 编码器轴设置线性旋转模式（仅本地编码器轴有效）

- 使能引脚: `Enable`
- 输入: `Axis`, `LineRotateMode`, `SoftLimitEnable`, `Plimit`, `Nlimit`, `Rotation`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### ENC_SetUnit — 编码器轴设置齿轮比（仅本地编码器轴有效）

- 使能引脚: `Enable`
- 输入: `Axis`, `PlusePerCycle`, `DisPerCycle`, `Numerator`, `Denotinator`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### ENC_StepCompare — 编码器轴步长比较

- 使能引脚: `Enable`
- 输入: `Axis`, `StartPosition`, `EndPosition`, `Step`, `Mode`, `Parameter`, `OutputEnable`, `InterruptMap`
- 输出: `Done`, `Busy`, `OutStatus`, `Position`, `CommandAborted`, `Error`, `ErrorID`

### ENC_TouchProbe — 编码器轴探针

- 使能引脚: `Enable`
- 输入: `Axis`, `ProbeID`, `TriggerEdge`, `TerminalSource`, `TriggerMode`, `WindowOnly`, `FirstPosition`, `LastPosition`
- 输出: `Done`, `Busy`, `CommandAborted`, `PosPosition`, `NegPosition`, `Error`, `ErrorID`

## EtherCAT 主站 ETC_*

### ETC_ReadParameter_CoE — EtherCAT读SDO指令

- 使能引脚: `Execute`
- 输入: `SlaveID`, `Index`, `SubIndex`, `DstLength`
- 输出: `Done`, `Busy`, `RelLength`, `Data`, `AbortCode`, `Error`, `ErrorID`

### ETC_RestartMaster — 重启EtherCAT主站

- 使能引脚: `Execute`
- 输入: `Master`
- 输出: `Done`, `Busy`, `CommandAborted`, `Error`, `ErrorID`

### ETC_WriteParameter_CoE — EtherCAT写SDO指令

- 使能引脚: `Execute`
- 输入: `SlaveID`, `Index`, `SubIndex`, `DstLength`, `Data`
- 输出: `Done`, `Busy`, `AbortCode`, `Error`, `ErrorID`

## TCP / UDP 套接字通讯

### TCP_Accept — TCP接受连接请求

- 使能引脚: `Execute`
- 输入: `ListeningSocket`
- 输出: `Connected`, `Busy`, `ConnectedSocket`, `Error`, `ErrorID`

### TCP_Close — TCP关闭连接

- 使能引脚: `Execute`
- 输入: `Socket`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`

### TCP_Connect — TCP发起连接请求

- 使能引脚: `Execute`
- 输入: `Socket`, `IPAddress`, `Port`
- 输出: `Connected`, `Busy`, `Error`, `ErrorID`

### TCP_Listen — TCP监听

- 使能引脚: `Execute`
- 输入: `Socket`, `Port`
- 输出: `Active`, `Busy`, `Error`, `ErrorID`

### TCP_Receive — TCP接收数据

- 使能引脚: `Execute`
- 输入: `Socket`, `Buffer`, `Size`
- 输出: `Done`, `Busy`, `ReceivedSize`, `Error`, `ErrorID`

### TCP_Send — TCP发送数据

- 使能引脚: `Execute`
- 输入: `Socket`, `Buffer`, `Size`
- 输出: `Done`, `Busy`, `SentSize`, `Error`, `ErrorID`

### UDP_Bind — UDP套接字绑定

- 使能引脚: `Enable`
- 输入: `Socket`, `Port`
- 输出: `Active`, `Busy`, `Error`, `ErrorID`

### UDP_JoinGroup — UDP加入组播群

- 使能引脚: `Enable`
- 输入: `Socket`, `GroupIP`
- 输出: `Status`, `Error`, `ErrorID`

### UDP_Receive — UDP接收数据

- 使能引脚: `Execute`
- 输入: `Socket`, `Buffer`, `Size`
- 输出: `Done`, `Busy`, `IPAddress`, `Port`, `ReceivedSize`, `Error`, `ErrorID`

### UDP_Send — UDP发送数据

- 使能引脚: `Execute`
- 输入: `Socket`, `IPAddress`, `Port`, `Buffer`, `Size`
- 输出: `Done`, `Busy`, `SentSize`, `Error`, `ErrorID`

## Modbus / 串口自由协议通讯

### MB_Client — 以太网Modbus主站通信指令

- 使能引脚: `Execute`
- 输入: `xDisconnect`, `dwIPAddr`, `diPort`, `iFuncCode`, `diDataAddr`, `iDataNums`, `iDataBuf`, `stConnectOpt`
- 输出: `xDone`, `xBusy`, `xError`, `dwErrorID`

### MB_Master — 串口Modbus主站通信指令

- 使能引脚: `Execute`
- 输入: `iPort`, `iAddr`, `iFuncCode`, `diDataAddr`, `iDataNums`, `iDataBuf`
- 输出: `xDone`, `xBusy`, `xError`, `dwErrorID`

### SerialRcv — 串口自由协议接收

- 使能引脚: `Enable`
- 输入: `iPort`, `iRcvBuf`, `iRcvSize`, `iTimeout`
- 输出: `xDone`, `xBusy`, `xError`, `dwErrorID`, `iReceived`

### SerialSR — 串口自由协议发送接收

- 使能引脚: `Execute`
- 输入: `Port`, `SendBuf`, `SendSize`, `RcvBuf`, `RcvSize`, `Timeout`
- 输出: `Done`, `Status`, `Sent`, `Received`

### SerialSend — 串口自由协议发送

- 使能引脚: `Execute`
- 输入: `iPort`, `iSendBuf`, `iSendSize`
- 输出: `xDone`, `xBusy`, `xError`, `dwErrorID`

## EtherNet/IP (CIP) 通讯 EIP_*

### EIP_Apply_Attributes — 应用属性指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Class`, `Instance`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`

### EIP_Close — CIP Class 3关闭连接指令

- 使能引脚: `Execute`
- 输入: `Handle`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`, `ErrorIDEx`

### EIP_Generic_Service — 通用CIP消息指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Service`, `Class`, `Instance`, `Attribute`, `WriteData`, `WriteDataSize`, `ReadData`, `ReadDataSize`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`, `ReceivedDataSize`

### EIP_Get_Attribute_Single — 获取单个属性指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Class`, `Instance`, `Attribute`, `ReadData`, `ReadDataSize`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`, `ReceivedDataSize`

### EIP_Get_Attributes_All — 获取全部属性指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Class`, `Instance`, `ReadData`, `ReadDataSize`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`, `ReceivedDataSize`

### EIP_NOP — 空指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Class`, `Instance`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`

### EIP_OpenWithDataSize — CIP Class 3创建指定数据长度的连接指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Timeout`, `DataSize`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`, `ErrorIDEx`, `Handle`

### EIP_Read — CIP Class 3读变量数值指令

- 使能引脚: `Execute`
- 输入: `Handle`, `SrcDat`, `NumberOfElements`, `DstDat` (IN_OUT)
- 输出: `Done`, `Busy`, `Error`, `ErrorID`, `ErrorIDEx`, `RcvSize`

### EIP_Reset — 复位指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Class`, `Instance`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`

### EIP_Set_Attribute_Single — 设置单个属性指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Class`, `Instance`, `Attribute`, `WriteData`, `WriteDataSize`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`

### EIP_Set_Attributes_All — 设置全部属性指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Class`, `Instance`, `WriteData`, `WriteDataSize`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`

### EIP_Start — 开始指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Class`, `Instance`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`

### EIP_Stop — 停止指令

- 使能引脚: `Execute`
- 输入: `IPAddress`, `Class`, `Instance`
- 输出: `Done`, `Busy`, `Error`, `ErrorCode`

### EIP_Write — CIP Class 3 写变量数值指令

- 使能引脚: `Execute`
- 输入: `Handle`, `DstDat`, `NumberOfElements`, `SrcDat`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`, `ErrorIDEx`

## CAN 自由协议通讯

### CANBus_DevRxMsg — CAN自由协议接收数据

- 使能引脚: `Enable`
- 输入: `DevId`, `RxFilterMsg`
- 输出: `xDone`, `xBusy`, `xError`, `eErrorID`, `udiFrameCnt`, `RxMsg`

### CANBus_DevTxMsg — CAN自由协议发送数据

- 使能引脚: `Execute`
- 输入: `DevId`, `TimeOutMs`, `TxMsg`
- 输出: `xDone`, `xBusy`, `xError`, `eErrorID`

## SFTP / OPCUA 网络通讯 (Easy)

### OPCUA_Server_Shutdown — OpcUA服务器关闭 `[Easy]`

- 使能引脚: `Execute`
- 输入: `stServerOpt`
- 输出: `xDone`, `xBusy`, `xError`, `dwErrorID`

### SFTP_CreateDir — 创建目录 `[Easy]`

- 使能引脚: `Execute`
- 输入: `stConnect`, `strDirName`, `strSubDirName`
- 输出: `xDone`, `xBusy`, `xError`, `iErrorCode`

### SFTP_DeleteFile — 删除文件 `[Easy]`

- 使能引脚: `Execute`
- 输入: `stConnect`, `strDirName`, `strFileName`
- 输出: `xDone`, `xBusy`, `xError`, `iErrorCode`

### SFTP_GetFile — 下载文件 `[Easy]`

- 使能引脚: `Execute`
- 输入: `stConnect`, `strServerDirName`, `strLocalDirName`, `strFileName`
- 输出: `xDone`, `xBusy`, `xError`, `iErrorCode`, `iRate`

### SFTP_GetFileList — 获取文件信息 `[Easy]`

- 使能引脚: `Execute`
- 输入: `stConnect`, `strDirName`, `diFileListSize`, `aFileList`
- 输出: `xDone`, `xBusy`, `xError`, `iErrorCode`, `iGetFileCount`

### SFTP_MoveFile — 移动文件 `[Easy]`

- 使能引脚: `Execute`
- 输入: `stConnect`, `strSrcDirName`, `strDestDirName`, `strFileName`
- 输出: `xDone`, `xBusy`, `xError`, `iErrorCode`

### SFTP_PutFile — 上传文件 `[Easy]`

- 使能引脚: `Execute`
- 输入: `stConnect`, `strLocalDirName`, `strServerDirName`, `strFileName`
- 输出: `xDone`, `xBusy`, `xError`, `iErrorCode`, `iRate`

### SFTP_RenameFile — 重命名文件 `[Easy]`

- 使能引脚: `Execute`
- 输入: `stConnect`, `strDirName`, `strFileName`, `strNewFileName`
- 输出: `xDone`, `xBusy`, `xError`, `iErrorCode`

## PID 过程控制

### PID — PID算法

- 使能引脚: `En`
- 输入: `Setpoint`, `Input`, `Mode`, `Paras`
- 输出: `Output`, `Error`, `ErrorID`

### PID_AT — 通用PID控制器

- 使能引脚: `Enable`
- 输入: `SP`, `PV`, `AI`, `PIDConfig`, `StartAT` (IN_OUT), `Kp` (IN_OUT), `Ti` (IN_OUT), `Td` (IN_OUT)
- 输出: `OutPWM`, `OutPercent`, `OutAO`, `PIDOutput`, `State`, `Error`, `ErrorBits`

### PID_ATC — 双极性温度PID控制器

- 使能引脚: `Enable`
- 输入: `SP`, `PV`, `AI`, `PIDConfig`, `StartAT` (IN_OUT), `Kp` (IN_OUT), `Ti` (IN_OUT), `Td` (IN_OUT), `CoolKp` (IN_OUT), `CoolTi` (IN_OUT), `CoolTd` (IN_OUT), `CoolCoefficient` (IN_OUT)
- 输出: `HeatPWM`, `HeatPercent`, `HeatAO`, `CoolPWM`, `CoolPercent`, `CoolAO`, `PIDOutput`, `State`, `Error`, `ErrorBits`

## 系统 / 时区 / 授权 / 本地模块

### GL20_WriteConfigParam — 本地扩展模块参数修改指令 `[Easy]`

- 使能引脚: `Execute`
- 输入: `Slot`, `Index`, `Length`, `Data`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`

### PARAS — 程序块授权校验指令

- 使能引脚: `En`
- 输入: `AuthCode`
- 输出: `Result`

### Prog_Auth — 授权校验

- 使能引脚: `Enable`
- 输入: `AuthCode`
- 输出: `Result`

### SysHC_Appbackup — 16位用户程序备份指令

- 使能引脚: `Execute`
- 输入: `StrBackupCfg`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`

### SysHC_NTPClient — NTP网络校时

- 使能引脚: `Enable`
- 输入: `dwIPAddress`, `diPort`, `diSyncTime`
- 输出: `xDone`, `xBusy`, `xError`, `dwErrorID`

### TZGET — 16位读时区指令

- 使能引脚: `Execute`
- 输入: 无
- 输出: `Done`, `Busy`, `Error`, `ErrorID`, `TimeZone`, `MinuteOffset`, `DSTInfo`

### TZSET — 16位写时区指令

- 使能引脚: `Execute`
- 输入: `TimeZone`, `MinuteOffset`, `DSTInfo`
- 输出: `Done`, `Busy`, `Error`, `ErrorID`


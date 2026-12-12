using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

class AutoShopHeadlessCompiler {
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr LoadLibrary(string path);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool SetDllDirectory(string path);
    [DllImport("kernel32.dll", CharSet = CharSet.Ansi, SetLastError = true)]
    static extern IntPtr GetProcAddress(IntPtr hMod, string name);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern IntPtr GetProcAddress(IntPtr hMod, IntPtr ordinal);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GetModuleHandleEx(uint dwFlags, IntPtr lpModuleName, out IntPtr phModule);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool VirtualProtect(IntPtr lpAddress, UIntPtr dwSize, uint flNewProtect, out uint lpflOldProtect);
    [DllImport("kernel32.dll")]
    static extern IntPtr GetCurrentProcess();
    [DllImport("kernel32.dll")]
    static extern bool TerminateProcess(IntPtr hProcess, uint uExitCode);
    [DllImport("gdi32.dll")]
    static extern IntPtr GetStockObject(int fnObject);
    [DllImport("ole32.dll")]
    static extern int CoInitialize(IntPtr pvReserved);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    delegate IntPtr AfxGetModStateFn();
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void NoopThis1(IntPtr pThis, int a);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate int GetIntByKeyFn(IntPtr pThis, int key);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate IntPtr GetPtrByKeyFn(IntPtr pThis, int key);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate IntPtr GetExeDirFn(IntPtr pRetCStr);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int ReadStFileCbFn(IntPtr pPath, IntPtr pOut1, IntPtr pOut2, IntPtr pOutType);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int AxisCbFn(int flag, IntPtr cstrName, IntPtr pListOut, IntPtr userData);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate void SetAxisCbFn(AxisCbFn cb, IntPtr userData);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int GetEncryptedFn(IntPtr cstrVal);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate IntPtr GetPtrFn();
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void CStrCtorW(IntPtr pThis, [MarshalAs(UnmanagedType.LPWStr)] string s);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void CStrDtor(IntPtr pThis);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate IntPtr CreateProjQueryerFn(IntPtr pThis, [MarshalAs(UnmanagedType.LPWStr)] string path);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate int CreateGCMQueryerFn(IntPtr pThis, IntPtr cstrVal, out IntPtr pHw, out IntPtr pIns, int flag);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate int GetFileListFn(IntPtr pThis, IntPtr pList, [MarshalAs(UnmanagedType.LPWStr)] string section);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate int GetNodeTextStrFn(IntPtr pThis, [MarshalAs(UnmanagedType.LPWStr)] string name, IntPtr pCStr);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate int SysResReadHwFn(IntPtr pThis, IntPtr cstrDevDll);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate void SetEncFmtFn(int fmt);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int GetEncFmtFn();
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate void SetFileSysVerFn(IntPtr cstrVer);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int InitSysVarDefFn(IntPtr s1, IntPtr s2, IntPtr s3, int i4);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int InitSysResFn(IntPtr pList, IntPtr s1, IntPtr s2, IntPtr s3, IntPtr s4, uint u5, IntPtr s6, int i7, int i8);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate void SetGcmModalFn(IntPtr cstrPlc);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void HwGetAddrRangeFn(IntPtr pHw, IntPtr pRange);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate void SetGcmAddrRangeFn(uint a, uint b, uint c, uint d);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int InitSysResCompFn(IntPtr pList);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate IntPtr CreateDmcFn(IntPtr pThis);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate int DmcSetStrFn(IntPtr pThis, [MarshalAs(UnmanagedType.LPWStr)] string s);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void DmcSetCStrRefFn(IntPtr pThis, IntPtr pCStrRef);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void DmcSet3PtrFn(IntPtr pThis, IntPtr a, IntPtr b, IntPtr c);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void StSetPreFn(IntPtr pThis, IntPtr pDmc, IntPtr pIns, IntPtr pErrList);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void StFindPreFn(IntPtr pThis, IntPtr pList, IntPtr pDmc, IntPtr pIns, IntPtr pErrList);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void StStartParseFn(IntPtr pThis, IntPtr pList, IntPtr pErrList);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate int StPretreatFn(IntPtr pThis, IntPtr pList, IntPtr pDmc, IntPtr pIns, IntPtr pErrList,
        int flag1, IntPtr pPlcCStrRef, int encoding, uint md5ver, ushort opt, int flag2);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate IntPtr CreateH530CreaterFn(IntPtr pThis);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate IntPtr CreateCompileExecuterFn(
        IntPtr pThis, IntPtr pFileList, [MarshalAs(UnmanagedType.LPWStr)] string prjDir,
        int mode, IntPtr pDmc, int bSilence, IntPtr pIns,
        uint opt0, uint opt1, uint opt2, uint opt3);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void ActionRunFn(IntPtr pThis);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int UpdateFileListFn(IntPtr pList);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int CheckHaveErrorFn();
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int GetMsgIdxFn(int idx, int page, IntPtr pMsg);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void TagErrCtor(IntPtr pThis);
    [UnmanagedFunctionPointer(CallingConvention.ThisCall)]
    delegate void TagErrDtor(IntPtr pThis);

    static NoopThis1 _noop1Keep;
    static GetIntByKeyFn _fakeMetric10Keep, _fakeMetric14Keep;
    static GetPtrByKeyFn _fakeFont18Keep;
    static IntPtr _fakeCFont;
    static GetExeDirFn _getExeDirKeep;
    static ReadStFileCbFn _readStKeep;
    static AxisCbFn _axisCbKeep;
    static GetEncryptedFn _getEncKeep;
    static CStrCtorW _cstrNew;
    static CStrDtor _cstrDel;
    static string _asDirGlobal;
    static List<string> _axisNames = new List<string>();
    static Dictionary<string, int> _progTypeMap = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);

    static void Noop1(IntPtr pThis, int a) { }
    static int FakeMetric10(IntPtr pThis, int key) { return 20; }
    static int FakeMetric14(IntPtr pThis, int key) { return 20; }
    static IntPtr FakeFont18(IntPtr pThis, int key) { return _fakeCFont; }

    static IntPtr MyGetExeDir(IntPtr pRetCStr) {
        _cstrNew(pRetCStr, _asDirGlobal);
        return pRetCStr;
    }

    static int MyGetEncrypted(IntPtr cstrVal) {
        IntPtr tmp = Marshal.AllocHGlobal(4);
        Marshal.WriteIntPtr(tmp, cstrVal);
        _cstrDel(tmp);
        Marshal.FreeHGlobal(tmp);
        return 0;
    }

    static int MyAxisCb(int flag, IntPtr cstrName, IntPtr pListOut, IntPtr userData) {
        int res = -1;
        if (cstrName != IntPtr.Zero && _axisNames.Count > 0) {
            string nm = Marshal.PtrToStringUni(cstrName);
            for (int i = 0; i < _axisNames.Count; i++) {
                if (string.Equals(_axisNames[i], nm, StringComparison.OrdinalIgnoreCase)) {
                    res = i;
                    break;
                }
            }
        }
        IntPtr tmp = Marshal.AllocHGlobal(4);
        Marshal.WriteIntPtr(tmp, cstrName);
        _cstrDel(tmp);
        Marshal.FreeHGlobal(tmp);
        return res;
    }

    static int ReadMfcCount(byte[] data, ref int pos) {
        int c = BitConverter.ToUInt16(data, pos); pos += 2;
        if (c == 0xffff) { c = BitConverter.ToInt32(data, pos); pos += 4; }
        return c;
    }

    static string ReadMfcCStr(byte[] data, ref int pos) {
        if (pos >= data.Length) return "";
        if (pos + 4 <= data.Length && data[pos] == 0xff && data[pos + 1] == 0xfe && data[pos + 2] == 0xff) {
            pos += 3;
            int len = data[pos++];
            if (len == 0xff) {
                len = BitConverter.ToUInt16(data, pos); pos += 2;
                if (len == 0xffff) { len = BitConverter.ToInt32(data, pos); pos += 4; }
            }
            string s = Encoding.Unicode.GetString(data, pos, len * 2);
            pos += len * 2;
            return s;
        }
        int blen = data[pos++];
        if (blen == 0xff) {
            blen = BitConverter.ToUInt16(data, pos); pos += 2;
            if (blen == 0xffff) { blen = BitConverter.ToInt32(data, pos); pos += 4; }
        }
        string bs = Encoding.GetEncoding(936).GetString(data, pos, blen);
        pos += blen;
        return bs;
    }

    static string ExtractStCodeFromFile(string path) {
        if (!File.Exists(path)) return null;
        byte[] data = File.ReadAllBytes(path);
        byte[] magic = new byte[20];
        Array.Copy(Encoding.ASCII.GetBytes("AutoShop"), magic, 8);
        int second = -1;
        for (int i = 0; i <= data.Length - 20; i++) {
            bool ok = true;
            for (int j = 0; j < 20; j++) if (data[i + j] != magic[j]) { ok = false; break; }
            if (ok) { second = i; }
        }
        if (second < 0 || second + 125 > data.Length) return null;
        string ver = Encoding.ASCII.GetString(data, second + 20, 5).TrimEnd('\0');
        int pos = second + 125;
        if (ver != "2.0") {
            pos += 4;
            ReadMfcCStr(data, ref pos);
            pos += 4;
            ReadMfcCStr(data, ref pos);
        }
        int nLvt = ReadMfcCount(data, ref pos);
        for (int k = 0; k < nLvt; k++) {
            int tag = BitConverter.ToUInt16(data, pos); pos += 2;
            if (tag == 0xffff) {
                pos += 2;
                int nlen = BitConverter.ToUInt16(data, pos); pos += 2;
                pos += nlen;
            }
            pos += 12;
            ReadMfcCStr(data, ref pos);
            ReadMfcCStr(data, ref pos);
            ReadMfcCStr(data, ref pos);
        }
        return ReadMfcCStr(data, ref pos);
    }

    static int MyReadStFile(IntPtr pPath, IntPtr pOut1, IntPtr pOut2, IntPtr pOutType) {
        string path = ReadCStrPtr(pPath);
        string code = ExtractStCodeFromFile(path);
        if (code == null) return 0;
        int pt = 6;
        if (_progTypeMap.ContainsKey(path)) pt = _progTypeMap[path];
        string out2 = (pt == 7 || pt == 8) ? Path.GetFileNameWithoutExtension(path).ToUpperInvariant() : "";
        _cstrDel(pOut1); _cstrNew(pOut1, code);
        _cstrDel(pOut2); _cstrNew(pOut2, out2);
        if (pOutType != IntPtr.Zero) Marshal.WriteInt32(pOutType, pt);
        return 1;
    }

    static IntPtr VSlot(IntPtr obj, int byteOffset) {
        IntPtr vt = Marshal.ReadIntPtr(obj);
        return Marshal.ReadIntPtr(vt, byteOffset);
    }

    static IntPtr MakeCStrVal(string s) {
        IntPtr buf = Marshal.AllocHGlobal(4);
        _cstrNew(buf, s);
        IntPtr val = Marshal.ReadIntPtr(buf);
        Marshal.FreeHGlobal(buf);
        return val;
    }

    static string ReadCStrPtr(IntPtr pCStrObj) {
        IntPtr pData = Marshal.ReadIntPtr(pCStrObj);
        return pData == IntPtr.Zero ? "" : Marshal.PtrToStringUni(pData);
    }

    static string JsonEsc(string s) {
        if (s == null) return "";
        StringBuilder sb = new StringBuilder(s.Length + 8);
        foreach (char c in s) {
            if (c == '\\') sb.Append("\\\\");
            else if (c == '"') sb.Append("\\\"");
            else if (c == '\r') sb.Append("\\r");
            else if (c == '\n') sb.Append("\\n");
            else if (c == '\t') sb.Append("\\t");
            else if (c < 0x20) sb.AppendFormat("\\u{0:x4}", (int)c);
            else sb.Append(c);
        }
        return sb.ToString();
    }

    class MsgItem {
        public int Page;
        public int Type;
        public int Level;
        public string Code;
        public string File;
        public string Detail;
        public string Message;
    }

    static int ExitNow(int code) {
        Console.Out.Flush();
        Console.Error.Flush();
        TerminateProcess(GetCurrentProcess(), (uint)code);
        return code;
    }

    static int Main(string[] args) {
        Console.OutputEncoding = Encoding.UTF8;
        if (args.Length < 2) {
            Console.Error.WriteLine("Usage: autoshop_compile.exe <decrypted_hcp_xml> <project_dir> [--autoshop-dir <dir>] [--axes a,b] [--json]");
            return 2;
        }
        string xmlPath = Path.GetFullPath(args[0]);
        string prjDir = Path.GetFullPath(args[1]).TrimEnd('\\') + "\\";
        string asDir = Environment.GetEnvironmentVariable("AUTOSHOP_DIR");
        if (string.IsNullOrEmpty(asDir)) asDir = @"D:\Inovance Control\AutoShop";
        bool jsonMode = false;
        int encFmt = -1;

        for (int i = 2; i < args.Length; i++) {
            if (args[i] == "--json") jsonMode = true;
            else if (args[i] == "--enc" && i + 1 < args.Length) encFmt = int.Parse(args[++i]);
            else if (args[i] == "--autoshop-dir" && i + 1 < args.Length) asDir = args[++i];
            else if (args[i] == "--axes" && i + 1 < args.Length) {
                foreach (var a in args[++i].Split(',')) {
                    string t = a.Trim();
                    if (t.Length > 0) _axisNames.Add(t);
                }
            }
        }

        try {
            if (!Directory.Exists(asDir)) throw new Exception("AutoShop directory not found: " + asDir);
            SetDllDirectory(asDir);
            Environment.CurrentDirectory = asDir;

            string[] dlls = {
                "InterfaceMgr.dll", "global.dll", "Parser.dll",
                "ElementEntity.dll", "CrossInfoEntity.dll", "SymbolConfig.dll",
                "H530SysResMgr.dll", "STCompiler.dll", "H530Converter.dll", "ChsRes.dll"
            };
            IntPtr hIf = IntPtr.Zero, hEE = IntPtr.Zero, hChsRes = IntPtr.Zero;
            foreach (var d in dlls) {
                IntPtr h = LoadLibrary(Path.Combine(asDir, d));
                if (h == IntPtr.Zero) throw new Exception("Failed to load " + d);
                if (d == "InterfaceMgr.dll") hIf = h;
                if (d == "ElementEntity.dll") hEE = h;
                if (d == "ChsRes.dll") hChsRes = h;
            }

            IntPtr p286 = Marshal.ReadIntPtr(hIf, 0xab854);
            IntPtr p600 = Marshal.ReadIntPtr(hIf, 0xab81c);
            IntPtr hMfc;
            GetModuleHandleEx(6, p286, out hMfc);
            var afxGetMod = (AfxGetModStateFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hMfc, (IntPtr)1137), typeof(AfxGetModStateFn));
            IntPtr pModState = afxGetMod();
            _noop1Keep = new NoopThis1(Noop1);
            IntPtr pNoop1 = Marshal.GetFunctionPointerForDelegate(_noop1Keep);
            IntPtr pFakeVt = Marshal.AllocHGlobal(0x200);
            for (int i = 0; i < 0x200; i += 4) Marshal.WriteIntPtr(pFakeVt, i, pNoop1);
            IntPtr pFakeApp = Marshal.AllocHGlobal(0x200);
            for (int i = 0; i < 0x200; i++) Marshal.WriteByte(pFakeApp, i, 0);
            Marshal.WriteIntPtr(pFakeApp, 0, pFakeVt);
            Marshal.WriteIntPtr(pModState, 4, pFakeApp);
            Marshal.WriteIntPtr(pModState, 8, hChsRes);
            Marshal.WriteIntPtr(pModState, 12, hChsRes);
            Marshal.WriteIntPtr(hIf, 0x133f6c, hChsRes);
            CoInitialize(IntPtr.Zero);

            _cstrNew = (CStrCtorW)Marshal.GetDelegateForFunctionPointer(p286, typeof(CStrCtorW));
            _cstrDel = (CStrDtor)Marshal.GetDelegateForFunctionPointer(p600, typeof(CStrDtor));

            // Redirect InterfaceMgr!g_GetExeDir in-process so Bin\STLang*\StLang.exe is found
            _asDirGlobal = asDir.TrimEnd('\\');
            IntPtr pGetExeDir = GetProcAddress(hIf, "?g_GetExeDir@@YA?AV?$CStringT@_WV?$StrTraitMFC_DLL@_WV?$ChTraitsCRT@_W@ATL@@@@@ATL@@XZ");
            if (pGetExeDir != IntPtr.Zero) {
                _getExeDirKeep = new GetExeDirFn(MyGetExeDir);
                IntPtr pDst = Marshal.GetFunctionPointerForDelegate(_getExeDirKeep);
                uint oldProt;
                if (VirtualProtect(pGetExeDir, (UIntPtr)16, 0x40, out oldProt)) {
                    int rel = pDst.ToInt32() - (pGetExeDir.ToInt32() + 5);
                    Marshal.WriteByte(pGetExeDir, 0, 0xE9);
                    Marshal.WriteInt32(pGetExeDir, 1, rel);
                    VirtualProtect(pGetExeDir, (UIntPtr)16, oldProt, out oldProt);
                }
            }

            IntPtr pIsH530 = GetProcAddress(hIf, "?m_bIsH530@CBaseData@@2HA");
            IntPtr pSilence = GetProcAddress(hIf, "?g_bSilence@@3HA");
            IntPtr pGetEnc = GetProcAddress(hIf, "?m_pGetEncrypted@CBaseData@@2P6AHV?$CStringT@_WV?$StrTraitMFC_DLL@_WV?$ChTraitsCRT@_W@ATL@@@@@ATL@@@ZA");
            if (pIsH530 != IntPtr.Zero) Marshal.WriteInt32(pIsH530, 1);
            if (pSilence != IntPtr.Zero) Marshal.WriteInt32(pSilence, 0);
            _getEncKeep = new GetEncryptedFn(MyGetEncrypted);
            if (pGetEnc != IntPtr.Zero) Marshal.WriteIntPtr(pGetEnc, Marshal.GetFunctionPointerForDelegate(_getEncKeep));

            // Set CLDData product version >= "5.0" so 5.03 LD files decode GBK instead of UTF-8
            IntPtr pSetLDProdVer = GetProcAddress(hIf, "?SetProductVer@CLDData@@SAXV?$CStringT@_WV?$StrTraitMFC_DLL@_WV?$ChTraitsCRT@_W@ATL@@@@@ATL@@@Z");
            if (pSetLDProdVer != IntPtr.Zero) {
                var setLDProdVer = (SetGcmModalFn)Marshal.GetDelegateForFunctionPointer(pSetLDProdVer, typeof(SetGcmModalFn));
                setLDProdVer(MakeCStrVal("5.01"));
            }

            // Wire headless grid metrics + stock CFont into ElementEntity.dll (0x10084a64)
            _fakeCFont = Marshal.AllocHGlobal(0x20);
            for (int i = 0; i < 0x20; i++) Marshal.WriteByte(_fakeCFont, i, 0);
            Marshal.WriteIntPtr(_fakeCFont, 0, pFakeVt);
            Marshal.WriteIntPtr(_fakeCFont, 4, GetStockObject(17));
            IntPtr pCfgVt = Marshal.AllocHGlobal(0x80);
            for (int i = 0; i < 0x80; i += 4) Marshal.WriteIntPtr(pCfgVt, i, pNoop1);
            _fakeMetric10Keep = new GetIntByKeyFn(FakeMetric10);
            _fakeMetric14Keep = new GetIntByKeyFn(FakeMetric14);
            _fakeFont18Keep = new GetPtrByKeyFn(FakeFont18);
            Marshal.WriteIntPtr(pCfgVt, 0x10, Marshal.GetFunctionPointerForDelegate(_fakeMetric10Keep));
            Marshal.WriteIntPtr(pCfgVt, 0x14, Marshal.GetFunctionPointerForDelegate(_fakeMetric14Keep));
            Marshal.WriteIntPtr(pCfgVt, 0x18, Marshal.GetFunctionPointerForDelegate(_fakeFont18Keep));
            IntPtr pFakeCfg = Marshal.AllocHGlobal(0x20);
            Marshal.WriteIntPtr(pFakeCfg, 0, pCfgVt);
            Marshal.WriteIntPtr(hEE, 0x84a64, pFakeCfg);

            // 1. Parse project XML via IProjectQueryer
            var getQC = (GetPtrFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?Instance@IQueryerCreater@@SAPAV1@XZ"), typeof(GetPtrFn));
            IntPtr pQC = getQC();
            var createPQ = (CreateProjQueryerFn)Marshal.GetDelegateForFunctionPointer(VSlot(pQC, 0x0c), typeof(CreateProjQueryerFn));
            IntPtr pPQ = createPQ(pQC, xmlPath);
            if (pPQ == IntPtr.Zero) throw new Exception("CreateProjectQueryer failed for: " + xmlPath);

            IntPtr pStr = Marshal.AllocHGlobal(4);
            _cstrNew(pStr, "");
            var getNodeStr = (GetNodeTextStrFn)Marshal.GetDelegateForFunctionPointer(VSlot(pPQ, 0x14), typeof(GetNodeTextStrFn));
            getNodeStr(pPQ, "project/GCMModal", pStr);
            string plcType = ReadCStrPtr(pStr);
            _cstrDel(pStr);
            _cstrNew(pStr, "");
            getNodeStr(pPQ, "project/HardwareFile", pStr);
            string hwFile = ReadCStrPtr(pStr);
            _cstrDel(pStr);
            Marshal.FreeHGlobal(pStr);

            if (string.IsNullOrEmpty(plcType)) plcType = "H6UA8";
            if (string.IsNullOrEmpty(hwFile)) hwFile = plcType + ".dll";
            string devDll = Path.Combine(Path.Combine(asDir, "device"), hwFile);

            IntPtr pList = Marshal.AllocHGlobal(32);
            for (int i = 0; i < 32; i++) Marshal.WriteByte(pList, i, 0);
            Marshal.WriteInt32(pList, 24, 10);
            var getFiles = (GetFileListFn)Marshal.GetDelegateForFunctionPointer(VSlot(pPQ, 0x00), typeof(GetFileListFn));
            getFiles(pPQ, pList, "project/file");

            // Resolve relative file paths in pList BEFORE InitSysRes / InitSysResComp
            IntPtr pn = Marshal.ReadIntPtr(pList, 4);
            while (pn != IntPtr.Zero) {
                IntPtr pp = new IntPtr(pn.ToInt32() + 8);
                string rel = ReadCStrPtr(pp + 0x0c);
                int progType0 = Marshal.ReadInt32(pp, 8);
                if (!string.IsNullOrEmpty(rel)) {
                    string full = Path.IsPathRooted(rel) ? rel : Path.Combine(prjDir, rel);
                    if (!Path.IsPathRooted(rel)) {
                        _cstrDel(pp + 0x0c);
                        _cstrNew(pp + 0x0c, full);
                    }
                    _progTypeMap[full] = progType0;
                }
                pn = Marshal.ReadIntPtr(pn, 0);
            }

            // 2. Load device hardware & instruction queryers
            var createGCM = (CreateGCMQueryerFn)Marshal.GetDelegateForFunctionPointer(VSlot(pQC, 0x04), typeof(CreateGCMQueryerFn));
            IntPtr pHw, pIns;
            int okGcm = createGCM(pQC, MakeCStrVal(devDll), out pHw, out pIns, 0);
            if (okGcm == 0) throw new Exception("CreateGCMQueryer failed for: " + devDll);

            // 3. Initialize ErrorCenter + SysResMgr (GBK encoding + HardwareInfo + AddrRange + SysVarDef + SysRes + SysResComp)
            var updateFL = (UpdateFileListFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?UpdateFileList@CErrorCenter@@SAXPAV?$CList@UtagFileProp@@AAU1@@@@Z"), typeof(UpdateFileListFn));
            updateFL(pList);

            IntPtr pSetEnc = GetProcAddress(hIf, "?SetProjEncodingFormat@IH530SysResMgr@@SAXW4EnumEncodingFormat@@@Z");
            if (pSetEnc != IntPtr.Zero && encFmt >= 0) {
                var setEnc = (SetEncFmtFn)Marshal.GetDelegateForFunctionPointer(pSetEnc, typeof(SetEncFmtFn));
                setEnc(encFmt);
            }

            var setGcmModal = (SetGcmModalFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?SetGCMModal@IH530SysResMgr@@SAXV?$CStringT@_WV?$StrTraitMFC_DLL@_WV?$ChTraitsCRT@_W@ATL@@@@@ATL@@@Z"), typeof(SetGcmModalFn));
            setGcmModal(MakeCStrVal(plcType));

            IntPtr pRange = Marshal.AllocHGlobal(16);
            Marshal.WriteInt32(pRange, 0, 0x02200000);
            Marshal.WriteInt32(pRange, 4, 0x02ffffff);
            Marshal.WriteInt32(pRange, 8, 0x02000000);
            Marshal.WriteInt32(pRange, 12, 0x021fffff);
            var getAddrRange = (HwGetAddrRangeFn)Marshal.GetDelegateForFunctionPointer(VSlot(pHw, 0x74), typeof(HwGetAddrRangeFn));
            getAddrRange(pHw, pRange);
            var setAddrRange = (SetGcmAddrRangeFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?SetGcmAddrRange@IH530SysResMgr@@SAXUtagGcmAddrRange@@@Z"), typeof(SetGcmAddrRangeFn));
            setAddrRange((uint)Marshal.ReadInt32(pRange, 0), (uint)Marshal.ReadInt32(pRange, 4), (uint)Marshal.ReadInt32(pRange, 8), (uint)Marshal.ReadInt32(pRange, 12));
            Marshal.FreeHGlobal(pRange);

            var getSRM = (GetPtrFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?GetSysResMgr@CInterfaceMgr@@SAPAVCSysResMgrBase@@XZ"), typeof(GetPtrFn));
            IntPtr pSRM = getSRM();
            if (pSRM != IntPtr.Zero) {
                var readHw = (SysResReadHwFn)Marshal.GetDelegateForFunctionPointer(VSlot(pSRM, 0x404), typeof(SysResReadHwFn));
                readHw(pSRM, MakeCStrVal(devDll));
            }

            string xmlDir = Path.Combine(asDir, "xml");
            var initSVD = (InitSysVarDefFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?InitSysVarDefRes@IH530SysResMgr@@SAHV?$CStringT@_WV?$StrTraitMFC_DLL@_WV?$ChTraitsCRT@_W@ATL@@@@@ATL@@00H@Z"), typeof(InitSysVarDefFn));
            initSVD(MakeCStrVal(Path.Combine(xmlDir, "SysDataTypeDef.xml")),
                MakeCStrVal(Path.Combine(xmlDir, "SysVarDef.xml")),
                MakeCStrVal(plcType), 1);

            var initSR = (InitSysResFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?InitSysRes@IH530SysResMgr@@SAHPAV?$CList@UtagFileProp@@AAU1@@@V?$CStringT@_WV?$StrTraitMFC_DLL@_WV?$ChTraitsCRT@_W@ATL@@@@@ATL@@111I1HH@Z"), typeof(InitSysResFn));
            initSR(pList, MakeCStrVal(prjDir),
                MakeCStrVal(Path.Combine(xmlDir, "SysDataTypeDef.xml")),
                MakeCStrVal(Path.Combine(xmlDir, "SysVarDef.xml")),
                MakeCStrVal(plcType), 0, MakeCStrVal(plcType), 0, 0);

            IntPtr pSetAxis = GetProcAddress(hIf, "?SetAxisMgrCallBack@IH530SysResMgr@@SAXP6AHHV?$CStringT@_WV?$StrTraitMFC_DLL@_WV?$ChTraitsCRT@_W@ATL@@@@@ATL@@AAV?$list@V?$CStringT@_WV?$StrTraitMFC_DLL@_WV?$ChTraitsCRT@_W@ATL@@@@@ATL@@V?$allocator@V?$CStringT@_WV?$StrTraitMFC_DLL@_WV?$ChTraitsCRT@_W@ATL@@@@@ATL@@@std@@@std@@PAX@Z2@Z");
            if (pSetAxis != IntPtr.Zero) {
                _axisCbKeep = new AxisCbFn(MyAxisCb);
                var setAxis = (SetAxisCbFn)Marshal.GetDelegateForFunctionPointer(pSetAxis, typeof(SetAxisCbFn));
                setAxis(_axisCbKeep, IntPtr.Zero);
            }

            var initComp = (InitSysResCompFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?InitSysResComp@IH530SysResMgr@@SAHPAV?$CList@UtagFileProp@@AAU1@@@@Z"), typeof(InitSysResCompFn));
            initComp(pList);

            // 4. Create CDataManageCenter_HC and bind project/hardware
            var getPub = (GetPtrFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?GetPublicMgr@CInterfaceMgr@@SAPAVCPublicMgr@@XZ"), typeof(GetPtrFn));
            IntPtr pPub = getPub();
            var createDmc = (CreateDmcFn)Marshal.GetDelegateForFunctionPointer(VSlot(pPub, 0x2c), typeof(CreateDmcFn));
            IntPtr pDMC = createDmc(pPub);
            var dmcInit = (DmcSetStrFn)Marshal.GetDelegateForFunctionPointer(VSlot(pDMC, 0x0c), typeof(DmcSetStrFn));
            dmcInit(pDMC, prjDir);
            IntPtr pGcmCStr = Marshal.AllocHGlobal(4);
            _cstrNew(pGcmCStr, devDll);
            var dmcSetGcm = (DmcSetCStrRefFn)Marshal.GetDelegateForFunctionPointer(VSlot(pDMC, 0x9c), typeof(DmcSetCStrRefFn));
            dmcSetGcm(pDMC, pGcmCStr);
            _cstrDel(pGcmCStr); Marshal.FreeHGlobal(pGcmCStr);
            var dmcSet3 = (DmcSet3PtrFn)Marshal.GetDelegateForFunctionPointer(VSlot(pDMC, 0x14), typeof(DmcSet3PtrFn));
            dmcSet3(pDMC, pHw, pIns, IntPtr.Zero);

            // Ensure Compile / Temp / STTemp directories exist
            Directory.CreateDirectory(Path.Combine(prjDir, "Temp"));
            Directory.CreateDirectory(Path.Combine(prjDir, "STTemp"));
            // 5. Initialize CSTCompiler & run ST pretreatment (required for full mode=2 compile!)
            var getST = (GetPtrFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?getInstance@CSTCompiler@@SAPAV1@XZ"), typeof(GetPtrFn));
            IntPtr pST = getST();
            if (pST != IntPtr.Zero) {
                IntPtr pStErrList = Marshal.AllocHGlobal(64);
                IntPtr pSent = Marshal.AllocHGlobal(32);
                for (int i = 0; i < 64; i++) Marshal.WriteByte(pStErrList, i, 0);
                for (int i = 0; i < 32; i++) Marshal.WriteByte(pSent, i, 0);
                Marshal.WriteIntPtr(pSent, 0, pSent);
                Marshal.WriteIntPtr(pSent, 4, pSent);
                Marshal.WriteIntPtr(pStErrList, 4, pSent);
                Marshal.WriteInt32(pStErrList, 8, 0);

                var stSetPre = (StSetPreFn)Marshal.GetDelegateForFunctionPointer(VSlot(pST, 0x7c), typeof(StSetPreFn));
                stSetPre(pST, pDMC, pIns, pStErrList);
                _readStKeep = new ReadStFileCbFn(MyReadStFile);
                IntPtr pReadSt = Marshal.GetFunctionPointerForDelegate(_readStKeep);
                Marshal.WriteIntPtr(pST, 0x230, pReadSt);
                Marshal.WriteIntPtr(pST, 0x234, pReadSt);

                var stFind = (StFindPreFn)Marshal.GetDelegateForFunctionPointer(VSlot(pST, 0xa0), typeof(StFindPreFn));
                stFind(pST, pList, pDMC, pIns, pStErrList);
                var stParse = (StStartParseFn)Marshal.GetDelegateForFunctionPointer(VSlot(pST, 0xac), typeof(StStartParseFn));
                stParse(pST, pList, pStErrList);
                IntPtr pPlcCStr = Marshal.AllocHGlobal(4);
                _cstrNew(pPlcCStr, plcType);
                var stPretreat = (StPretreatFn)Marshal.GetDelegateForFunctionPointer(VSlot(pST, 0xa8), typeof(StPretreatFn));
                Marshal.WriteInt32(pST, 0x4c0, 0);
                stPretreat(pST, pList, pDMC, pIns, pStErrList, 0, pPlcCStr, 0, 0, 0, 0);
                _cstrDel(pPlcCStr); Marshal.FreeHGlobal(pPlcCStr);
            }

            // Ensure full file paths in pList right before CreateCompileExecuter
            // (InitSysRes / StartSTPretreatCompile may normalize some entries back to relative!)
            pn = Marshal.ReadIntPtr(pList, 4);
            while (pn != IntPtr.Zero) {
                IntPtr pp = new IntPtr(pn.ToInt32() + 8);
                string rel = ReadCStrPtr(pp + 0x0c);
                if (!string.IsNullOrEmpty(rel) && !Path.IsPathRooted(rel)) {
                    string full = Path.Combine(prjDir, rel);
                    _cstrDel(pp + 0x0c);
                    _cstrNew(pp + 0x0c, full);
                }
                pn = Marshal.ReadIntPtr(pn, 0);
            }

            // 6. Execute full H530 project compiler synchronously (mode=2 = Compile All!)
            string compileDir = Path.Combine(prjDir, "Compile");
            Directory.CreateDirectory(compileDir);
            var getCF = (GetPtrFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?getInstance@CH530CompileFactory@@SAPAV1@XZ"), typeof(GetPtrFn));
            IntPtr pCF = getCF();
            var createCreater = (CreateH530CreaterFn)Marshal.GetDelegateForFunctionPointer(VSlot(pCF, 0x04), typeof(CreateH530CreaterFn));
            IntPtr pCreater = createCreater(pCF);
            var createExec = (CreateCompileExecuterFn)Marshal.GetDelegateForFunctionPointer(VSlot(pCreater, 0x00), typeof(CreateCompileExecuterFn));
            IntPtr pExec = createExec(pCreater, pList, prjDir, 2 /*Compile All*/, pDMC, 0 /*bSilence=0*/, IntPtr.Zero /*bIsSimulation=0*/, 0, 8, 8, 0);

            IntPtr pErrBuf = Marshal.AllocHGlobal(4);
            Marshal.WriteInt32(pErrBuf, 0);
            Marshal.WriteIntPtr(pExec, 0x11c, pErrBuf);
            IntPtr pAction = new IntPtr(pExec.ToInt32() + 4);
            var runAction = (ActionRunFn)Marshal.GetDelegateForFunctionPointer(VSlot(pAction, 0), typeof(ActionRunFn));
            runAction(pAction);
            Marshal.FreeHGlobal(pErrBuf);

            // 7. Collect all messages from CErrorCenter
            var checkErr = (CheckHaveErrorFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?CheckHaveError@CErrorCenter@@SAHXZ"), typeof(CheckHaveErrorFn));
            int hasErr = checkErr();
            var msgCtor = (TagErrCtor)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "??0tagErrorMessage@@QAE@XZ"), typeof(TagErrCtor));
            var msgDtor = (TagErrDtor)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "??1tagErrorMessage@@QAE@XZ"), typeof(TagErrDtor));
            var getMsg = (GetMsgIdxFn)Marshal.GetDelegateForFunctionPointer(GetProcAddress(hIf, "?GetMessageW@CErrorCenter@@SAHJW4EnumErrorDisplayPage@@PAUtagErrorMessage@@@Z"), typeof(GetMsgIdxFn));

            List<MsgItem> msgs = new List<MsgItem>();
            IntPtr pMsg = Marshal.AllocHGlobal(0x60);
            for (int page = 1; page <= 4; page++) {
                for (int idx = 0; idx < 5000; idx++) {
                    msgCtor(pMsg);
                    int got = getMsg(idx, page, pMsg);
                    if (got == 0) { msgDtor(pMsg); break; }
                    msgs.Add(new MsgItem {
                        Page = page,
                        Code = ReadCStrPtr(pMsg + 0),
                        File = ReadCStrPtr(pMsg + 4),
                        Detail = ReadCStrPtr(pMsg + 8),
                        Message = ReadCStrPtr(pMsg + 20),
                        Type = Marshal.ReadInt32(pMsg, 0x18),
                        Level = Marshal.ReadInt32(pMsg, 0x20),
                    });
                    msgDtor(pMsg);
                }
            }
            Marshal.FreeHGlobal(pMsg);

            int errCount = 0, warnCount = 0;
            foreach (var m in msgs) {
                if (!string.IsNullOrEmpty(m.Code) && m.Code.StartsWith("E")) errCount++;
                else if (m.Type == 1 && !string.IsNullOrEmpty(m.Code) && m.Code != "") errCount++;
                else if (!string.IsNullOrEmpty(m.Code) && m.Code.StartsWith("W")) warnCount++;
            }
            bool ok = (hasErr == 0 && errCount == 0);

            if (jsonMode) {
                StringBuilder sb = new StringBuilder();
                sb.Append("{");
                sb.AppendFormat("\"ok\":{0},\"check_have_error\":{1},\"error_count\":{2},\"warning_count\":{3},\"plc_model\":\"{4}\",\"hardware_file\":\"{5}\",\"messages\":[",
                    ok ? "true" : "false", hasErr, errCount, warnCount, JsonEsc(plcType), JsonEsc(hwFile));
                for (int i = 0; i < msgs.Count; i++) {
                    var m = msgs[i];
                    if (i > 0) sb.Append(",");
                    sb.AppendFormat("{{\"page\":{0},\"type\":{1},\"code\":\"{2}\",\"file\":\"{3}\",\"detail\":\"{4}\",\"message\":\"{5}\"}}",
                        m.Page, m.Type, JsonEsc(m.Code), JsonEsc(m.File), JsonEsc(m.Detail), JsonEsc(m.Message));
                }
                sb.Append("]}");
                Console.WriteLine(sb.ToString());
            } else {
                Console.WriteLine("PLC: {0} ({1})", plcType, hwFile);
                foreach (var m in msgs) {
                    Console.WriteLine("  [{0}] {1}", string.IsNullOrEmpty(m.Code) ? "INFO" : m.Code, m.Message);
                }
                Console.WriteLine("Result: {0} (errors={1}, warnings={2})", ok ? "OK" : "FAILED", errCount, warnCount);
            }
            return ExitNow(ok ? 0 : 1);
        } catch (Exception ex) {
            if (jsonMode) {
                Console.WriteLine("{{\"ok\":false,\"error_count\":1,\"internal_error\":\"{0}\",\"messages\":[]}}", JsonEsc(ex.Message));
            } else {
                Console.Error.WriteLine("Internal error: " + ex.Message);
            }
            return ExitNow(2);
        }
    }
}

"""RP2350B sensor pin-review profile. Dimensions in mm, top view, +Y up.
See docs/PINS.md. Nothing in this module authorizes assembly.
"""


def accepts(category, p):
    return (category=="sensor_hub" and p.get("mode")!="concept" and
            p["mcu"]=="RP2350B" and p["sensor_type"]=="温湿度/气压/VOC" and
            int(p["channels"]) in range(1,5) and p["vin"] in ("5V","USB-5V") and
            p["vcore"]=="3.3V" and set(p["interfaces"])=={"USB","UART","I2C"})


def rp_pins():
    """RP2350 datasheet Fig 3, plus electrical pad 81 (EasyEDA C42415655)."""
    functions = dict(zip([*range(77,81),*range(1,5),*range(6,10),*range(11,15),
                          *range(16,24),*range(25,29),*range(36,41),*range(42,50),*range(52,59)],
                         [f"GPIO{i}" for i in range(48)]))
    functions.update({i:"IOVDD" for i in (5,15,24,29,41,50,60,76)})
    functions.update({i:"DVDD" for i in (10,32,51)})
    functions.update(dict(enumerate("XIN XOUT".split(),30)))
    functions.update(dict(enumerate("SWCLK SWDIO RUN".split(),33)))
    functions.update(dict(enumerate(("ADC_AVDD IOVDD VREG_AVDD VREG_PGND VREG_LX VREG_VIN "
                                      "VREG_FB USB_DM USB_DP USB_OTP_VDD QSPI_IOVDD QSPI_SD3 "
                                      "QSPI_SCLK QSPI_SD0 QSPI_SD2 QSPI_SD1 QSPI_SS").split(),59)))
    functions[81]="GND_EP"
    nets=dict(GPIO0="UART_TX",GPIO1="UART_RX",GPIO4="I2C_SDA",GPIO5="I2C_SCL",
              IOVDD="3V3",DVDD="CORE_1V1",ADC_AVDD="3V3_A",SWCLK="SWD_CLK",SWDIO="SWD_IO",
              XOUT="XOUT",XIN="XTAL_IN",VREG_PGND="GND",VREG_VIN="3V3",VREG_FB="CORE_1V1",
              USB_DM="USB_DN",USB_OTP_VDD="3V3",QSPI_IOVDD="3V3",GND_EP="GND")
    return [(functions[i],nets.get(functions[i],"" if functions[i].startswith("GPIO") else functions[i]))
            for i in range(1,82)]


def usb_pins(dp,dn,vin):
    numbers="A1B12 A4B9 B8 A5 B7 A6 A7 B6 A8 B5 B4A9 B1A12 1 2 3 4".split()
    nets=["GND",vin,"","USB_CC1",dn,dp,dn,dp,"","USB_CC2",vin,"GND"]+["GND"]*4
    return [dict(number=num,name="USB_"+num,net=net) for num,net in zip(numbers,nets)]


def populate(p, part):
    parts=[]
    def add(key,block,ref,pins,custom=None):
        if custom:
            value,fp,kind,price,code,w,d,h=custom
            item=dict(lib_key=key,ref_hint=ref,value=value,footprint=fp,price=price,
                      height=h,size=[w,d],kind=kind,block=block,lcsc=code,
                      confidence="candidate" if code else "none",note="估值，需选型与封装复核",
                      pins=[dict(name=n,net=v) for n,v in pins])
        else:
            item=part(key,block,pins,ref)
        for i,pin in enumerate(item["pins"],1):
            pin["number"]=str(i)
            pin["name"]+=f"_{i}"
        parts.append(item)
        return item

    def pair(key,a,b,block="power",custom=None):
        return add(key,block,dict(CAP="C",R="R",L="L",FERRITE="FB")[key.split("_")[0]],
                   [("1",a),("2",b)],custom)

    def resistor(value,a,b):
        pair("R_"+value,a,b,"core",(value+"Ω","0402","passive",.01,"",1,.5,.4))

    def cap(net,value="100N"):
        custom={"4U7":("4.7µF","0402","passive",.12,"",1,.5,.5),
                "15P":("15pF C0G","0402","passive",.03,"",1,.5,.4)}.get(value)
        pair("CAP_"+value,net,"GND",custom=custom)

    def header(nets):
        item=add("CONN_HDR_1X4","io","J",[(f"P{i}",v) for i,v in enumerate(nets,1)])
        item.update(size=[10.16,5.8],height=8.54)

    # Four paired power contacts share lands. 1..4 are the shell anchors.
    usb=add("CONN_USB_C","power","J",[])
    usb.update(size=[10,8],pins=usb_pins("DP","DM","VIN"))
    for n in ("USB_CC1","USB_CC2"):
        pair("R_5K1",n,"GND")
    add("FUSE_PTC","power","F",[("IN","VIN"),("OUT","VIN_F")])
    add("TVS_5V","power","D",[("K","VIN_F"),("A","GND")])
    add("NCP1117","power","U",[("GND","GND"),("OUT","3V3"),("IN","VIN_F"),("TAB","3V3")],
        ("NCP1117ST33T3G","SOT-223","power",.8,"C26537",6.5,7,1.8))
    cap("VIN_F","10U")
    cap("3V3","10U")
    pair("FERRITE","3V3","3V3_A")
    add("MCU_RP2350B","core","U",rp_pins())
    pair("L_3U3","VREG_LX","CORE_1V1","core",("AOTA-B201610S3R3-101-T","0806","passive",1.3,"C42411119",2,1.6,1))
    resistor("33","3V3","VREG_AVDD")
    for n in ("3V3","CORE_1V1","VREG_AVDD"):
        cap(n,"4U7")
    for n in ["3V3"]*10+["CORE_1V1"]*3+["3V3_A"]:
        cap(n)
    add("XTAL_12M","core","Y",[("X1","XTAL_IN"),("CASE","GND"),("X2","XTAL_OUT"),("CASE","GND")])
    pair("R_1K","XOUT","XTAL_OUT","core")
    for n in ("XTAL_IN","XTAL_OUT"):
        cap(n,"15P")
    add("SENSOR_BME680","sense","U",list(zip("GND CSB SDI SCK SDO VDDIO GND VDD".split(),
        "GND 3V3 I2C_SDA I2C_SCL GND 3V3 GND 3V3".split())))
    cap("3V3")
    cap("3V3")
    channels=int(p["channels"])
    adc=[("ADDR","GND"),("ALERT",""),("GND","GND")]
    adc.extend((f"AIN{i}",f"AIN{i}" if i<channels else "") for i in range(4))
    add("ADC_ADS1115","analog","U",adc+[("VDD","3V3"),("SDA","I2C_SDA"),("SCL","I2C_SCL")])
    cap("3V3")
    for i in range(channels):
        header([f"AIN{i}","GND","3V3","GND"])
    add("USBLC6","io","U",[("IO1","DP"),("GND","GND"),("IO2","DM"),("IO2","DM"),("VBUS","VIN"),("IO1","DP")])
    resistor("27","DP","USB_DP")
    resistor("27","DM","USB_DN")
    add("FLASH","core","U",list(zip("CS IO1 IO2 GND IO0 CLK IO3 VCC".split(),
        "QSPI_SS QSPI_SD1 QSPI_SD2 GND QSPI_SD0 QSPI_SCLK QSPI_SD3 3V3".split())),
        ("W25Q16JVSSIQ","SOIC-8","memory",2,"C82317",5.3,8,.9))
    cap("3V3")
    for n in ("QSPI_SS","RUN","I2C_SDA","I2C_SCL"):
        pair("R_10K",n,"3V3","core")
    pair("R_1K","QSPI_SS","BOOT","core")
    header(["3V3","GND","UART_TX","UART_RX"])
    header(["SWD_CLK","SWD_IO","RUN","GND"])
    header(["BOOT","GND","3V3","GND"])
    return parts

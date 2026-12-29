"""Land-pattern review layout. Grid paths are seeded inside the actual copper.
The mechanical cutouts and assembly layers remain explicitly unsupported.
"""
from collections import defaultdict
from heapq import heappop, heappush
from math import ceil, floor


def lands(key):
    """Return (x,y,width,height) in schematic pin order. See docs/PINS.md."""
    if key=="MCU_RP2350B":
        side=[(-4.908,round(3.8-.4*i,2),.665,.2) for i in range(20)]
        pads=[]
        for _ in range(4):
            pads.extend(side)
            side=[(-y,x,h,w) for x,y,w,h in side]
        return pads+[(0,0,3.4,3.4)]
    if key=="CONN_USB_C":
        row=[(-3.2,.6),(-2.4,.6)]+[(-1.75+.5*i,.3) for i in range(8)]+[(2.4,.6),(3.2,.6)]
        return [(x,2.474,w,1.3) for x,w in row]+[(4.325,1.706,1.2,2),(4.325,-2.474,1.2,1.8),
                (-4.325,-2.474,1.2,1.8),(-4.325,1.706,1.2,2)]
    if key=="NCP1117":
        return [(2.97,y,2.5,1.1) for y in (-2.3,0,2.3)]+[(-2.97,0,2.34,3.6)]
    if key=="SENSOR_BME680":
        return [(x,y,.4,.4) for x in (1.2,-1.2) for y in (x,x/3,-x/3,-x)]
    if key in ("ADC_ADS1115","FLASH","USBLC6"):
        n,p,d,w,h={"ADC_ADS1115":(5,.5,2.11,.28,1.62),"FLASH":(4,1.27,3.53,.63,2.25),
                   "USBLC6":(3,.95,1.25,.55,1)}[key]
        return [((i-(n-1)/2)*p*s,-d*s,w,h) for s in (1,-1) for i in range(n)]
    if key=="CONN_HDR_1X4":
        return [((i-1.5)*2.54,1.8 if i%2 else -1.8,1.,2.2) for i in range(4)]
    if key=="XTAL_12M":
        return [(x,y,1.4,1.15) for x,y in [(-1.1,-.85),(1.1,-.85),(1.1,.85),(-1.1,.85)]]
    offsets={"L_3U3":(1,1,1.6),"CAP_10U":(.95,1,1.4),"FUSE_PTC":(2,1.5,3.4),"TVS_5V":(2.5,2.3,2.2)}
    x,w,h=offsets.get(key,(.5,.55,.6))
    return [(-x,0,w,h),(x,0,w,h)]


def place(design):
    board=design["board"]
    board["length_mm"]=max(82.,board["length_mm"])
    # Extend the analogue row away from the sensor and leave the regulator clear.
    extra=max(0,int(design["params"]["channels"])-2)
    board["width_mm"]=max(66.+12*extra,board["width_mm"])
    cx,cy=round(board["length_mm"]/2),round(board["width_mm"]/2)
    positions=dict(J1=(0,4-cy),F1=(-12,12-cy),D1=(-19,12-cy),U1=(-28,14-cy),
                   U2=(0,0),U3=(-31,18),U4=(-22,1),U5=(0,12-cy),U6=(-3,17),
                   FB1=(11,7),L1=(3,8),Y1=(-1,-12))
    positions.update({f"C{i}":pt for i,pt in enumerate([
        (-22,18-cy),(-34,14-cy),(-1,9),(4,11),(8,6),(-8,2),(-8,-2),(-5,-8),
        (-3,-8),(2,-8),(8,-4),(8,0),(8,4),(-4,10),(-6,8),(-8,0),(0,-8),
        (8,2),(11,4),(-4,-12),(2,-12),(-34,18),(-28,18),(-22,6)],1)})
    positions["C25"]=(-7,19)
    positions.update({f"R{i}":pt for i,pt in enumerate([
        (-7,8-cy),(7,8-cy),(8,8),(-2,-10),(6,13),(3,13),
        (-7,15),(4,-8),(-15,5),(-15,7),(-9,13)],1)})
    locations={}
    for item in design["parts"]:
        ref=item["ref"]
        if item["lib_key"]=="CONN_HDR_1X4":
            first=item["pins"][0]["net"]
            xy=(-34,-10+6*(int(first[-1])-extra)) if first.startswith("AIN") else {
                "3V3":(-18,23),"SWD_CLK":(16,-14),"BOOT":(14,20)}[first]
        else:
            xy=positions[ref]
        pads=lands(item["lib_key"])
        assert len(pads)==len(item["pins"])
        w,h=item["size"]
        locations[ref]=dict(x=cx+xy[0],y=cy+xy[1],w=ceil(max(w,max(2*abs(x)+a for x,y,a,b in pads))*500)/500,
                            d=ceil(max(h,max(2*abs(y)+b for x,y,a,b in pads))*500)/500,rot=0.,block=item["block"])
    return locations


def route(design,placements):
    # State indexes combine layer and position. Route keepouts and via keepouts
    # are independent, so via barrels cannot intersect SMD pads, even on one net.
    board=design["board"]
    stride=int(board["length_mm"]*5)+1
    rows=int(board["width_mm"]*5)+1
    plane=stride*rows
    if plane>2000000:
        raise ValueError("板框超出精细布线网格容量")
    occ=[0]*(2*plane)
    hole=[0]*plane
    pads=[]
    tps=[]
    terminals=defaultdict(list)
    ids={n:i for i,n in enumerate(design["nets"],1)}

    def mark(array,i,net):
        array[i]=net if array[i] in (0,net) else -1

    for x in range(stride):
        for y in range(rows):
            if min(x,y,stride-1-x,rows-1-y)<3:
                i=x+y*stride
                occ[i]=occ[i+plane]=hole[i]=-1
    for part in design["parts"]:
        ref=part["ref"]
        pl=placements[ref]
        for pin,(dx,dy,w,h) in zip(part["pins"],lands(part["lib_key"])):
            x,y=round(pl["x"]+dx,3),round(pl["y"]+dy,3)
            net=pin["net"]
            owner=ids.get(net,-1)
            pad=dict(ref=ref,pin=pin["name"],number=pin["number"],net=net,x=x,y=y,
                     dia=min(w,h),width=w,height=h,layer=1)
            pads.append(pad)
            if part["pins"][0]["net"]=="BOOT" and net in ("3V3","GND") and pin["number"] in ("2","3"):
                tps.append(dict(ref=ref+"."+pin["number"],net=net,x=x,y=y))
            if net:
                pos=round(x*5)+stride*round(y*5)
                terminals[net].append(pos)
                # Reserve access on both sides of the fine-pitch land rows.
                axis=stride if h>w else 1
                if min(w,h)<.5 and max(w,h)>.5:
                    for di in range(-5,6):
                        mark(occ,pos+di*axis,owner)

            for i in range(floor(5*(x-w/2-.5)),ceil(5*(x+w/2+.5))+1):
                for j in range(floor(5*(y-h/2-.5)),ceil(5*(y+h/2+.5))+1):
                    distance=max(0,abs(i/5-x)-w/2)**2+max(0,abs(j/5-y)-h/2)**2
                    if distance<.23**2-1e-8:
                        mark(occ,i+j*stride,owner)
                    if distance<.43**2:
                        hole[i+j*stride]=-1
    def point(i):
        i%=plane
        return i%stride,i//stride

    def manhattan(a,b):
        x,y=point(a)
        u,v=point(b)
        return abs(x-u)+abs(y-v)

    def search(start,end,owner):
        q=[(0,0,start,0)]
        prev={start:None}
        cost={start:0}
        u,v=point(end)
        while q and len(prev)<80000:
            _,g,i,d=heappop(q)
            if i==end:
                path=[]
                while i is not None:
                    path.append(i)
                    i=prev[i]
                return path
            if g!=cost[i]:
                continue
            for delta in (1,-1,stride,-stride,plane if i<plane else -plane):
                j=i+delta
                via=abs(delta)==plane
                if occ[j] not in (0,owner) or (via and hole[i%plane] not in (0,owner)):
                    continue
                score=g+(24 if via else 1 if d==delta else 3)
                if score<cost.get(j,10**9):
                    cost[j]=score
                    prev[j]=i
                    x,y=point(j)
                    heappush(q,(score+1.6*(abs(x-u)+abs(y-v)),score,j,delta))
        return None

    lines={1:[],2:[]}
    vias={}
    failed=[]
    halo=[i+j*stride for i in range(-2,3) for j in range(-2,3) if i*i+j*j<=6]
    # Direct return path from VREG_PGND (62) to grounded exposed pad.
    cpu=next(p for p in design["parts"] if p["lib_key"]=="MCU_RP2350B")
    center=placements[cpu["ref"]]
    ep=round(center["x"]*5)+stride*round(center["y"]*5)
    pgnd=ep+17+stride*25
    for pos in [pgnd-stride*i for i in range(26)]+[ep+i for i in range(18)]:
        for delta in (0,1,-1,stride,-stride):
            mark(occ,pos+delta,ids["GND"])
        for delta in halo:
            mark(hole,pos+delta,ids["GND"])
    # Protect one possible escape to the back face before long tracks
    # can surround a pin. No actual hole is emitted unless used.
    for net,pts in sorted(terminals.items(),key=lambda pair:(len(pair[1]),pair[0])):
        owner=ids[net]
        for pos in pts:
            reserved=False
            for n in range(2,16):
                if reserved:
                    break
                for delta in (stride,-stride,1,-1):
                    v=pos+n*delta
                    if not 3*stride<v<plane-3*stride or hole[v] not in (0,owner):
                        continue
                    if any(occ[v+k] not in (0,owner) or occ[v+plane+k] not in (0,owner) for k in halo):
                        continue
                    if any(occ[pos+k*delta] not in (0,owner) for k in range(n)):
                        continue
                    for k in range(n):
                        mark(occ,pos+k*delta,owner)
                    for k in halo:
                        mark(occ,v+k,owner)
                        mark(occ,v+plane+k,owner)
                        mark(hole,v+k,owner)
                    reserved=True
                    break
    for net,pts in sorted(terminals.items(),key=lambda pair:({'3V3': 4, 'GND': 4, 'CORE_1V1': 4} .get(pair[0],len(pair[1])),pair[0])):
        owner=ids[net]
        if net=="GND":
            pts=[pgnd,ep]+[t for t in pts if t not in (pgnd,ep)]
        tree={pts[0]}
        remaining=set(pts[1:])
        while remaining:
            _,start,end=min((manhattan(a,b),a,b) for a in remaining for b in tree)
            if net=="GND" and len(tree)==1:
                start,end=ep,pgnd
            remaining.remove(start)
            path=search(start,end,owner)
            if not path:
                failed.append(f"{net}: {point(start)} to {point(end)}")
                tree.add(start)
                continue
            tree.add(start)
            origin=path[0]
            for idx,(i,j) in enumerate(zip(path,path[1:])):
                if abs(i-j)==plane:
                    pos=i%plane
                    x,y=point(pos)
                    vias[pos]=dict(net=net,x=x/5,y=y/5,dia=.54356,drill=.30)
                    for k in halo:
                        mark(occ,pos+k,owner)
                        mark(occ,pos+plane+k,owner)
                    for a in range(-3,4):
                        for b in range(-3,4):
                            if a*a+b*b<=12 and (a or b) and 0<=pos+a+b*stride<plane:
                                hole[pos+a+b*stride]=-1
                    origin=j
                else:
                    for k in (0,1,-1,stride,-stride,stride-1,stride+1,-stride+1,-stride-1):
                        mark(occ,i+k,owner)
                    for k in halo:
                        mark(hole,i%plane+k,owner)
                    if j==start or path[idx+2]-j!=j-i:
                        x,y=point(origin)
                        u,v=point(j)
                        layer=1+origin//plane
                        lines[layer].append(dict(net=net,layer=layer,x1=x/5,y1=y/5,x2=u/5,y2=v/5,w=.15))
                        origin=j
    return dict(top=lines[1],bottom=lines[2],vias=list(vias.values()),pads=pads,test_points=tps,unrouted=failed)

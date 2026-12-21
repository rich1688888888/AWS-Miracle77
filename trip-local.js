/* Route corridors and nearby distances are computed on the visitor's device. */
(() => {
    const rad = value => value * Math.PI / 180;
    function position(value) {
        if (!Array.isArray(value) || value.length !== 2 || value.some(x => typeof x !== 'number' || !Number.isFinite(x)) ||
            value[0] < 118 || value[0] > 123 || value[1] < 21 || value[1] > 27) throw Error('目前僅提供臺灣與離島範圍查詢');
        return value;
    }
    function distance(a, b) {
        const h = Math.sin(rad(b[1]-a[1])/2)**2 + Math.cos(rad(a[1]))*Math.cos(rad(b[1]))*Math.sin(rad(b[0]-a[0])/2)**2;
        return 6371000 * 2 * Math.asin(Math.min(1, Math.sqrt(h)));
    }
    function segmentDistance(point, a, b) {
        const scale = 111195 * Math.cos(rad(point[1]));
        const ax=(a[0]-point[0])*scale, ay=(a[1]-point[1])*111195;
        const dx=(b[0]-a[0])*scale, dy=(b[1]-a[1])*111195, length=Math.hypot(dx,dy);
        const t=length ? Math.max(0,Math.min(1,-(ax*dx+ay*dy)/(length*length))) : 0;
        return [Math.hypot(ax+t*dx,ay+t*dy), t*length];
    }
    function bearing(a, b) {
        const delta=rad(b[0]-a[0]), lat1=rad(a[1]), lat2=rad(b[1]);
        return (Math.atan2(Math.sin(delta)*Math.cos(lat2), Math.cos(lat1)*Math.sin(lat2)-Math.sin(lat1)*Math.cos(lat2)*Math.cos(delta))*180/Math.PI+360)%360;
    }
    const angle = (a,b) => Math.abs(((a-b+540)%360)-180);
    function travelHeading(value) {
        const match=/^(?:由|自)?(北|東北|東|東南|南|西南|西|西北)(?:往|向)(北|東北|東|東南|南|西南|西|西北)$/.exec(String(value || '').replaceAll(' ',''));
        const compass={北:0,東北:45,東:90,東南:135,南:180,西南:225,西:270,西北:315};
        return match && angle(compass[match[1]],compass[match[2]])===180 ? compass[match[2]] : null;
    }
    function approach(row, origin, target, motion) {
        const {heading,accuracy,speed}=motion;
        let note='行進方向或定位精度不足，僅顯示周邊候選', eligible=false;
        if (heading != null && accuracy != null && speed != null && accuracy<=30 && speed>=2.5) {
            const delta=angle(heading,bearing(origin,target));
            const lateral=distance(origin,target)*Math.abs(Math.sin(rad(delta)));
            const known=travelHeading(row.direction);
            if(delta>45) note='位於側方或後方，不發出提醒';
            else if(lateral>25) note='偏離行進線，可能為平行道路，不發出提醒';
            else if(known===null) note='官方行駛方向不明，僅顯示候選';
            else if(angle(known,heading)>60) note='與官方行駛方向不符，不發出提醒';
            else {eligible=distance(origin,target)<=250;note='前方且行駛方向符合；仍需依現場道路確認';}
        }
        return {alert_eligible:eligible,approach_note:note};
    }
    function activePoints(dataset, includeSpeed) {
        if(includeSpeed && window.MIRACLE77_AUTH?.user?.vip!==true) throw Error('請先登入 VIP 帳號');
        const found=[];
        for(const row of dataset) {
            if(row.coordinate_status!=='verified' || row.record_role==='group' ||
                ['planned','announcement_only'].includes(row.operational_status) || (row.geometry_type && row.geometry_type!=='Point'))continue;
            if(!includeSpeed && /測速/.test(row.type || '') && !/多功能|租賃/.test(row.type || ''))continue;
            const coord=[Number(row.longitude),Number(row.latitude)];
            try {position(coord);}catch {continue;}
            found.push([row,coord]);
        }
        return found;
    }
    function publicPoint(row, coord, metres) {
        return {...Object.fromEntries(['id','city','district','location','type','rules','equipment_mode','direction'].map(k=>[k,row[k] || ''])),
            position:coord,distance_m:Math.round(metres)};
    }
    async function dataset(includeSpeed) {
        const current=window.MIRACLE77_TRAFFIC?.();
        if(includeSpeed && current?.scope!=='all')throw Error('VIP 點位尚未載入完成，請稍後重試');
        if(current?.rows?.length)return current.rows;
        return (await window.MIRACLE77_DATA.loadCore()).rows;
    }
    let lastRouteAt=0;
    async function route(payload) {
        const start=position(payload.start), end=position(payload.end), radius=payload.radius ?? 300;
        if(distance(start,end)<30)throw Error('起點與終點過於接近');
        if(![100,300,500].includes(radius))throw Error('請選擇有效的沿線查詢範圍');
        const rows=await dataset(payload.include_speed===true);
        const points=activePoints(rows,payload.include_speed===true);
        if(Date.now()-lastRouteAt<1100)throw Error('請稍候一秒再查詢路線');
        lastRouteAt=Date.now();
        const response=await fetch(`https://router.project-osrm.org/route/v1/driving/${start.join(',')};${end.join(',')}?overview=full&geometries=geojson&steps=false`,{signal:AbortSignal.timeout(25000)});
        if(!response.ok)throw Error('路線服務暫時無法連線，請稍後重試');
        const data=await response.json(), result=data.routes?.[0], line=result?.geometry?.coordinates;
        if(data.code!=='Ok' || !line || line.length<2 || line.length>25000)throw Error('找不到可用路線，請改選道路附近的位置');
        line.forEach(position);
        if(data.waypoints?.some(p=>p.distance>1000))throw Error('選取位置距離可行駛道路過遠，請重新選點');
        const grid=new Map(), progress=[];
        let travelled=0;
        for(let i=0;i<line.length-1;i++) {
            const a=line[i],b=line[i+1];progress.push(travelled);travelled+=distance(a,b);
            for(let x=Math.floor(Math.min(a[0],b[0])*100);x<=Math.floor(Math.max(a[0],b[0])*100);x++) {
                for(let y=Math.floor(Math.min(a[1],b[1])*100);y<=Math.floor(Math.max(a[1],b[1])*100);y++) {
                    const key=x+','+y;
                    if(!grid.has(key))grid.set(key,[]);
                    grid.get(key).push(i);
                }
            }
        }
        const found=[];
        for(const [row,coord] of points) {
            const x=Math.floor(coord[0]*100),y=Math.floor(coord[1]*100),candidates=new Set();
            for(const dx of [-1,0,1])for(const dy of [-1,0,1])for(const index of grid.get((x+dx)+','+(y+dy)) || [])candidates.add(index);
            let best=Infinity, along=0, heading=null;
            for(const index of candidates) {
                const [offset,leg]=segmentDistance(coord,line[index],line[index+1]);
                if(offset<best && distance(line[index],line[index+1])>0.1){
                    best=offset;along=progress[index]+leg;
                    heading=bearing(line[index],line[index+1]);
                }
            }
            if(best<=radius){
                const known=travelHeading(row.direction);
                const notes=[];
                if(best>25)notes.push('離路線超過 25 公尺，可能在其他道路');
                if(known===null)notes.push('方向未確認');
                else if(angle(known,heading)>60)notes.push('與路線方向不符');
                else notes.push('方向相符，仍需核對道路');
                found.push({...publicPoint(row,coord,best),along_m:Math.round(along),route_note:notes.join(' · ')});
            }
        }
        found.sort((a,b)=>a.along_m-b.along_m);
        return {geometry:result.geometry,distance_m:Math.round(result.distance),duration_s:Math.round(result.duration),
            points:found,radius_m:radius,dataset_version:rows[0]?.dataset_version,provider:'OSRM / OpenStreetMap；裝置端沿線計算'};
    }
    async function nearby(payload) {
        const point=position(payload.position);
        for(const [key,limit] of [['heading',360],['accuracy',10000],['speed',150]]) {
            const value=payload[key];
            if(value!=null && (typeof value!=='number' || !Number.isFinite(value) || value<0 || value>limit))throw Error('定位方向、精度或速度格式錯誤');
        }
        const rows=await dataset(payload.include_speed===true), found=[];
        for(const [row,coord] of activePoints(rows,payload.include_speed===true)) {
            const metres=distance(point,coord);
            if(metres<=1000)found.push({...publicPoint(row,coord,metres),...approach(row,point,coord,payload)});
        }
        found.sort((a,b)=>a.distance_m-b.distance_m);
        return {points:found.slice(0,20),radius_m:1000,alert_radius_m:250,dataset_version:rows[0]?.dataset_version,provider:'裝置端距離計算'};
    }
    window.MIRACLE77_LOCAL_TRIP={route,nearby,distance,segmentDistance,approach,activePoints};
})();

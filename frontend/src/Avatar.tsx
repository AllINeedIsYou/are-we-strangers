import { useEffect, useState } from 'react';
import type { MediaAsset } from './domain';
import { useMediaURL } from './MediaView';
export default function Avatar({asset,initial,className=''}:{asset?:MediaAsset;initial:string;className?:string}){
 const {url}=useMediaURL(asset?.id,asset?.url);
 const [failed,setFailed]=useState(false);useEffect(()=>setFailed(false),[url]);
 return <span className={`avatar ${className} ${url&&!failed?'has-image':''}`}>{url&&!failed?<img src={url} alt="Аватар профиля" onError={()=>setFailed(true)}/>:initial}</span>;
}

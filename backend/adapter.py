"""Adapter boundary. This package intentionally has no hardware transport."""
from typing import Protocol
import math

class RobotAdapter(Protocol):
    def apply(self, op: str, args: dict, dt: float = 0) -> None: ...
    def snapshot(self) -> dict: ...

class MockAdapter:
    def __init__(self):
        self.state = dict(x=0.0,y=0.0,heading=0.0,posture='伏せ',battery=85,moving=False,motion_mode='未確認')
    def snapshot(self): return dict(self.state)
    def apply(self,op,args,dt=0):
        s=self.state
        if op=='stand': s['posture']='立位'
        if op=='free_walk': s['motion_mode']='歩行モード（モック）'
        if op=='sit':
            s['posture']='伏せ'
            s['motion_mode']='未確認'
        if op=='sdk_sit':
            s['posture']='座位'
            s['motion_mode']='未確認'
        if op=='rise_sit':
            s['posture']='立位'
            s['motion_mode']='未確認'
        if op in ('hello','heart'):
            s['last_gesture']=op+'（モック）'
        if op=='stop': s['moving']=False
        if op=='move':
            angle=math.radians(s['heading']+{'forward':0,'backward':180,'left':90,'right':-90}[args['DIRECTION']])
            s['x']+=math.cos(angle)*args['SPEED']*dt
            s['y']+=math.sin(angle)*args['SPEED']*dt
            s['moving']=True
        if op=='turn':
            s['heading']=(s['heading']+args['SPEED']*dt*(1 if args['DIRECTION']=='left' else -1))%360
            s['moving']=True

"""Optional local mock runtime for exported Python. Never connects to hardware."""
import time
from backend.adapter import MockAdapter

class MockRobot:
    def __init__(self): self.adapter=MockAdapter()
    def stand(self): self.adapter.apply('stand',{})
    def free_walk(self): self.adapter.apply('free_walk',{})
    def sit(self): self.adapter.apply('sit',{})
    def sdk_sit(self): self.adapter.apply('sdk_sit',{})
    def rise_sit(self): self.adapter.apply('rise_sit',{})
    def hello(self): self.adapter.apply('hello',{})
    def heart(self): self.adapter.apply('heart',{})
    def stop(self): self.adapter.apply('stop',{})
    def close(self): self.stop()
    def battery(self): return self.adapter.snapshot()['battery']
    def wait(self,seconds):
        if not 0 <= seconds <= 10: raise ValueError('seconds must be 0..10')
        time.sleep(seconds)
    def wait_until(self, predicate):
        deadline=time.monotonic()+3
        while not predicate():
            if time.monotonic()>=deadline:raise ValueError('condition wait exceeded 3 seconds')
            time.sleep(0.05)
    def move(self,direction,speed,seconds):
        if direction not in ('forward','backward','left','right') or not 0<=speed<=1: raise ValueError('invalid movement')
        self.wait(seconds); self.adapter.apply('move',{'DIRECTION':direction,'SPEED':speed},seconds); self.stop()
    def turn(self,direction,speed,seconds):
        if direction not in ('left','right') or not 0<=speed<=90: raise ValueError('invalid turn')
        self.wait(seconds); self.adapter.apply('turn',{'DIRECTION':direction,'SPEED':speed},seconds); self.stop()

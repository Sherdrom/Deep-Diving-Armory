"""Offline-only read gate. No write, decision, activation or model loading on import."""
import json
import torch
if __package__ in (None, ''):
    from recall import ARCH, D, HERE, contract, load, pin, require
else:
    from .recall import ARCH, D, HERE, contract, load, pin, require

POLICY = 'b5fe40d3678c3f74889c2bb6574478b25f733666eba883d9a7a04d0663b588d1'
READ = 'f419a5e611d8e6ec8a23cd718dec7b6117a83bd9f7043934cc5b08750d03c938'


def bind():
    spec = (HERE/'read_policy.json').read_bytes()
    require(pin(spec)==POLICY and pin((HERE/'READ.md').read_bytes())==READ, 'read contract')
    cfg = json.loads(spec)
    require(cfg['architecture']==ARCH and cfg['assembly']==contract()['assembly']=='offline_only',
            'read architecture')
    return load((HERE/'model.json').read_bytes(), cfg['projection'])


def ordered_mask(n, legal, mask, keep=None):
    """One G1 domain. Indices are positions in x, not room IDs. Keep has its own gate."""
    require(type(n) is int and n>0, 'node count')
    if legal is None or mask is None:
        return None
    require(len(legal)==len(mask)<=64 and all(type(i) is int and 0<=i<n for i in legal)
            and len(set(legal))==len(legal) and all(type(v) is bool for v in mask)
            and (keep is None or type(keep) is int and 0<=keep<n), 'ordered domain')
    result = torch.zeros(n,dtype=torch.bool)
    for i, valid in zip(legal,mask):
        result[i] = valid and i!=keep
    return result


def gate(x, scene, rows, allowed):
    """Batched float64. 'allowed' is [batch,nodes] bool or None. No in-place edits.
    Only changes the two projection inputs. Never use the result as an action mask.
    """
    require(x.ndim==3 and x.size(-1)==14 and x.size(1)>0 and scene.shape==(len(x),16)
            and rows.shape==(*x.shape[:2],2), 'input shapes')
    require(all(v.dtype==D and torch.isfinite(v).all() for v in (x,scene,rows)), 'observation')
    for bits in (x[:,:,[5,8,9,10]],scene[:,[0,8,10]]):
        require(((bits==0)|(bits==1)).all(),'observation flags')
    require((x[:,:,8].sum(1)==1).all() and (x[:,:,9].sum(1)==scene[:,0]).all()
            and (x[:,:,10].sum(1)==scene[:,10]).all(), 'scene/node mismatch')
    require(((x[:,:,4]>=0)&(x[:,:,4]<=1)).all() and ((x[:,:,6]>=0)&(x[:,:,6]<=1)).all(),
            'age or distance')
    require(((rows>=0)&(rows<=1)).all() and ((rows[:,:,1]==0)|(rows[:,:,1]==rows[:,:,0])).all(),
            'recall columns')
    if allowed is None:
        return torch.zeros_like(rows)
    require(allowed.dtype==torch.bool and allowed.shape==x.shape[:2]
            and (allowed.sum(1)<=64).all() and not (allowed & x[:,:,9].bool()).any(), 'new goal domain')
    free = (scene[:,[0,8,10]]==0).all(1) & (allowed.sum(1)>=2)
    fresh = (x[:,:,5]==1) & (x[:,:,4]<1)
    take = free[:,None] & allowed & (x[:,:,8]==0) & (x[:,:,6]>=1./6.) & ~fresh
    return torch.where(take[:,:,None],rows,torch.zeros_like(rows))

// UTA1 vertex animation: time deltas predicted from the two nearest vertices of the first frame.
// Positions keep 1/16 unit, normals five bits an angle. Data is per shape: x, y, z low bytes, high bytes, two angles, each by vertex then frame.
typedef struct{Num pos[3][4],first[3],nor[2][3];P2 same[2];}AM;
static int near2(const int*y,int v,int i,int*a,int*b){int da=1<<30,db=1<<30;*a=*b=0;for(int j=0;j<i;j++){int d=abs(y[j*3]-y[i*3])+abs(y[j*3+1]-y[i*3+1])+abs(y[j*3+2]-y[i*3+2]);if(d<da){db=da;*b=*a;da=d;*a=j;}else if(d<db){db=d;*b=j;}}if(i<2)*b=*a;return 0;}
static void anim(Rc*r,u8*o,const u16*sh,int ns){AM*M=malloc(sizeof*M);for(P2*p=(P2*)M;p<(P2*)(M+1);p++)p->a=p->b=16384,p->n=0;
 for(int s=0;s<ns;s++){int F=sh[s*2],V=sh[s*2+1],N=F*V;int*y=calloc(V*3,4),*t=calloc(V*3,4),*q=calloc(V*3,4),*par=calloc(V*2,4),*nn=calloc(V*2,4),*w=calloc(V*3,4),*wn=calloc(V*2,4),*mag=calloc(V,4);
  for(int f=0;f<F;f++){
   if(!r->dec)for(int v=0;v<V;v++){for(int c=0;c<3;c++){w[v*3+c]=(i32)(int16_t)(w[v*3+c]+(o[c*N+v*F+f]|o[(3+c)*N+v*F+f]<<8));}for(int c=0;c<2;c++)wn[v*2+c]=(wn[v*2+c]+o[(6+c)*N+v*F+f])&255;}
   int still=0;if(f){still=1;if(!r->dec)for(int v=0;v<V&&still;v++){for(int c=0;c<3;c++)still&=((w[v*3+c]+2)>>2)==y[v*3+c];for(int c=0;c<2;c++)still&=((wn[v*2+c]+4)>>3&31)==nn[v*2+c];}still=!x(r,&M->same[0],!still);}
   for(int v=0;v<V;v++){int res=0;
    for(int c=0;c<3;c++){int g=r->dec?0:(w[v*3+c]+2)>>2,old=y[v*3+c],nw;
     if(!f){int pr=v?y[(v-1)*3+c]:0;nw=pr+num(r,&M->first[c],0,g-pr);}
     else if(still)nw=old;
     else{int pr=v?(q[par[v*2]*3+c]+q[par[v*2+1]*3+c])>>1:0;int k=MIN(3,mag[v]);int d=num(r,&M->pos[c][k],v?MIN(3,mag[par[v*2]]):0,g-old-pr);res+=abs(d);nw=old+pr+d;}
     q[v*3+c]=nw-old;y[v*3+c]=nw;int d=(f?nw-old:nw)*4;if(r->dec){o[c*N+v*F+f]=d;o[(3+c)*N+v*F+f]=d>>8;}}
    if(!still)mag[v]=res>8?3:res>2?2:res>0?1:0;
    for(int c=0;c<2;c++){int g=r->dec?0:(wn[v*2+c]+4)>>3&31,old=nn[v*2+c],nw=old;if(!still||!f){int d=(g-old)&31;if(d>15)d-=32;d=num(r,&M->nor[c][!f?2:mag[v]>1],mag[v],d);nw=(old+d)&31;}
     nn[v*2+c]=nw;if(r->dec)o[(6+c)*N+v*F+f]=(nw-old)*8;}}
   if(!f)for(int v=1;v<V;v++)near2(y,V,v,&par[v*2],&par[v*2+1]);
  }
  o+=(size_t)N*8;free(y);free(t);free(q);free(par);free(nn);free(w);free(wn);free(mag);}
 free(M);}
